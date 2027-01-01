"""Reduce small responses to measurements; no observation store or page loop."""
import json
from collections import defaultdict
from csv import DictReader
from datetime import datetime
from io import BytesIO, StringIO
from math import isfinite
from pathlib import Path
from time import sleep
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import yaml

from .http import fred_key, get, local_setting, mospi_login, redact

COUNTRIES = ["IND", "USA", "CHN", "JPN", "DEU", "GBR", "FRA", "CAN", "BRA", "KOR"]
WDI = ["NY.GDP.MKTP.KD.ZG", "NY.GDP.PCAP.KD", "FP.CPI.TOTL.ZG", "SL.UEM.TOTL.ZS", "SP.POP.TOTL", "NE.TRD.GNFS.ZS", "BN.CAB.XOKA.GD.ZS", "SP.DYN.LE00.IN"]
IMF = ["NGDP_RPCH", "PCPIPCH", "GGXWDG_NGDP", "GGXCNL_NGDP"]
US_SERIES = ["GDPC1", "CPIAUCSL", "CPIAUCNS", "INDPRO", "PAYEMS", "UNRATE", "RSAFS", "FEDFUNDS", "DGS10", "DGS2", "BOPGSTB", "TOTBKCR", "DCOILWTICO", "CPIUFDNS", "CPIENGNS"]
RECEIPTS = Path("reports/audit_evidence.json")


def observations(row, samples, fields):
    periods = defaultdict(set)
    for series, period, value in samples:
        if value in (None, "", "."):
            continue
        if not isfinite(float(value)) or not period or period in periods[series]:
            raise ValueError("Invalid sample")
        periods[series].add(period)
    dates = [date for group in periods.values() for date in group]
    row.update(result="sample" if dates else "empty", records=len(dates),
               first=min(dates, default=None), last=max(dates, default=None),
               fields=fields, coverage={k: sorted(v) for k, v in sorted(periods.items())})


def weo(row, response):
    data = response["data"]
    ds, schema = data["dataSets"][0], data["structures"][0]
    dimensions = schema["dimensions"]
    keys = dimensions["series"]
    if [k["id"] for k in keys] != ["COUNTRY", "INDICATOR", "FREQUENCY"]:
        raise ValueError("Unexpected WEO key")
    periods = dimensions["observation"][0]["values"]
    samples, updates = [], {}
    for code, series in ds.get("series", {}).items():
        iso, indicator, freq = [dim["values"][int(i)]["id"]
                                for dim, i in zip(keys, code.split(":"), strict=True)]
        if freq != "A":
            raise ValueError("Unexpected WEO frequency")
        label = f"{iso}/{indicator}"
        for index, obs in series["observations"].items():
            samples.append((label, periods[int(index)]["value"], obs[0]))
        attrs = dict(zip([a["id"] for a in schema["attributes"]["series"]],
                         series.get("attributes", [])))
        if attrs.get("COUNTRY_UPDATE_DATE"):
            updates[label] = attrs["COUNTRY_UPDATE_DATE"]
    observations(row, samples, ["COUNTRY", "INDICATOR", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"])
    row["flow"] = schema["links"][0]["urn"]
    if row["id"] == "weo_window":
        row["country_updates"] = updates
    for field, value in zip(schema["attributes"].get("dataSet", []), ds.get("attributes", [])):
        if field["id"] in ("PUBLICATION_DATE", "UPDATE_DATE") and value:
            row[field["id"]] = value[0]
    for code, group in ds.get("dimensionGroupAttributes", {}).items():
        if not code.startswith("0:0:") or len(ds.get("series", {})) != 1:
            continue
        for attr, value in zip(schema["attributes"]["dimensionGroup"], group):
            if attr["id"] in ("LATEST_ACTUAL_ANNUAL_DATA", "BASE_YEAR",
                              "START_END_MONTHS_OF_REPORTING_YEAR") and value:
                row[attr["id"]] = value[0]


def summarize(row, body):
    """Only accept actual numeric observations. HTML and schema evidence stay distinct."""
    if not body:
        return
    name = row["id"]
    if name.startswith("india_"):
        from pypdf import PdfReader
        doc = PdfReader(BytesIO(body))
        row.update(result="document", pages=len(doc.pages))
    elif row["media"] == "text/html":
        row["result"] = "unexpected_html" if name.endswith(("_meta", "_file")) else "html"
    elif name.endswith("_spec"):
        spec = yaml.safe_load(body)
        row.update(result="metadata", version=spec["info"]["version"],
                   paths={path: [p["name"] for p in methods["get"]["parameters"]]
                          for path, methods in spec["paths"].items()})
    elif name.endswith("_meta") and body.startswith(b"PK"):
        row.update(result="workbook_header")
    elif name == "oecd_dsd":
        root = ElementTree.fromstring(body)
        row.update(result="metadata", flow=root.find(".//{*}Dataflow").attrib,
                   fields=[x.attrib["id"] for x in root.findall(".//{*}Dimension[@id]")])
    elif name == "oecd_cli":
        reader = DictReader(StringIO(body.decode("utf-8-sig")))
        samples = []
        for r in reader:
            dimensions = ("FREQ", "MEASURE", "UNIT_MEASURE", "ACTIVITY", "ADJUSTMENT",
                          "TRANSFORMATION", "TIME_HORIZ", "METHODOLOGY")
            if [r[k] for k in dimensions] != ["M", "LI", "IX", "_Z", "AA", "IX", "_Z", "H"]:
                raise ValueError("Unexpected CLI dimensions")
            samples.append((r["REF_AREA"], r["TIME_PERIOD"], r["OBS_VALUE"]))
        observations(row, samples, reader.fieldnames)
    elif name.startswith("wb_") or name in ("wdi", "wdi_meta", "wdi_early"):
        data = json.loads(body)
        if "message" in data[0]:
            row.update(result="api_error", message_id=data[0]["message"][0]["id"])
            return
        page, rows = data
        row["page"] = page
        if name.startswith("wb_"):
            meta = next(x for x in rows if x["id"] == name[3:] and x["source"]["id"] == "2")
            row.update(result="metadata", code=meta["id"], title=meta["name"],
                       fields=list(meta), definition_present=bool(meta["sourceNote"]))
            return
        observations(row, ((r["countryiso3code"] + "/" + r["indicator"]["id"], r["date"],
                            r["value"]) for r in rows), list(rows[0]) if rows else [])
    elif name in ("mospi_cpi", "mospi_iip", "cpi_groups", "cpi_item", "cpi_back"):
        data = json.loads(body)
        row["page"] = data.get("meta_data")
        if not data["statusCode"]:
            row["result"] = "api_error"
            return
        samples = []
        for item in data["data"]:
            month = datetime.strptime(item["month"], "%B").month  # noqa: DTZ007 - only the input month name is used
            series = "/".join(str(item[k]) for k in ("baseyear", "base_year", "state", "sector",
                              "group", "subgroup", "item", "category", "sub_category") if item.get(k))
            samples.append((series, f"{item['year']}-{month:02d}", item["index"]))
        observations(row, samples, list(data["data"][0]) if samples else [])
    elif name in ("imf_dsd", "imf_dictionary", "imf_concepts"):
        data = json.loads(body)["data"]
        row.update(result="metadata", fields=list(data))
        if name == "imf_dsd":
            row["version"] = data["dataflows"][0]["version"]
            dimensions = data["dataStructures"][0]["dataStructureComponents"]["dimensionList"]
            row["dimensions"] = [x["id"] for x in dimensions["dimensions"]]
        if name == "imf_dictionary":
            row["codes"] = [x["id"] for x in data["codelists"][0]["codes"] if x["id"] in IMF]
    elif name.startswith(("fred_", "alfred_")):
        data = json.loads(body)
        route = name.split(":", 1)[0]
        params = parse_qs(urlsplit(row["url"]).query)
        series_id = params["series_id"][0]
        row["series_id"] = series_id
        if "observations" in data:
            if route == "alfred_asof":
                asof = params["realtime_start"][0]
                if not data["realtime_start"] == data["realtime_end"] == asof:
                    raise ValueError("Unexpected real-time period")
                row["as_of"] = asof
            observations(row, ((series_id, x["date"], x["value"]) for x in data["observations"]),
                         ["date", "realtime_start", "realtime_end", "value"])
            row["returned"] = len(data["observations"])
        else:
            field = {"fred_meta": "seriess", "alfred_dates": "vintage_dates",
                     "fred_release": "releases"}[route]
            row.update(result="metadata" if data[field] else "empty", returned=len(data[field]),
                       fields=[field])
            if field == "vintage_dates":
                row["dates"] = data[field]
            elif field == "seriess" and data[field]:
                series = data[field][0]
                if series["id"] != series_id:
                    raise ValueError("FRED series identifier mismatch")
                row["metadata"] = {k: series[k] for k in (
                    "observation_start", "observation_end", "frequency_short", "units",
                    "seasonal_adjustment_short", "last_updated")}
        row["total"] = data.get("count")
    elif name.startswith(("weo", "imf_")):
        weo(row, json.loads(body))
    else:
        row["result"] = "needs_review"


def probes(source, key):
    # The audited public URLs are also the replay manifest. Never replay denied requests.
    reviewed = {r["id"]: r for r in json.loads(RECEIPTS.read_text(encoding="utf8"))}
    groups = {"wdi": ["wdi"], "imf": ["imf_dsd", "weo_window", "imf_india", "imf_usa"],
              "history": ["wdi_early", "weo_first", "cpi_back"],
              "mospi": ["cpi_groups", "cpi_item", "mospi_iip"],
              "oecd": ["oecd_dsd", "oecd_cli"], "rbi": ["rbi_rates"],
              "releases": ["india_cpi", "india_nov", "india_gdp", "india_iip"]}
    for group, names in groups.items():
        if source == group or (source == "all" and group not in ("releases", "history")):
            for name in names:
                yield name, reviewed[name]["url"], ""
    if source in ("all", "fred", "us") and key:
        base = "https://api.stlouisfed.org/fred/series"
        requests = [
            ("fred_meta", "", ""), ("fred_release", "/release", ""),
            ("fred_sample", "/observations", "&limit=2&sort_order=desc"),
            ("alfred_dates", "/vintagedates", "&limit=2&sort_order=desc"),
            ("alfred_asof", "/observations", ("&limit=2&sort_order=desc"
             "&realtime_start=2024-06-30&realtime_end=2024-06-30"))]
        for code in US_SERIES if source == "us" else ["GDPC1"]:
            for name, path, params in requests:
                if source == "us" and name == "fred_release":
                    continue
                label = f"{name}:{code}" if source == "us" else name
                yield label, base + path + f"?series_id={code}&file_type=json" + params, key


def run(source):
    key = fred_key() if source in ("all", "fred", "us") else ""
    if not key and source in ("all", "fred", "us"):
        print("FRED/ALFRED: credential_required (no request)")
    receipt = []
    token = ""
    if source == "mospi-auth":
        login, token = mospi_login()
        print("mospi_login", login["http"], login["result"])
        receipt.append(login)
    blocked = set()
    for name, url, credential in probes("mospi" if token else source, key):
        if token and name not in ("cpi_groups", "mospi_iip"):
            continue
        if token:
            # One extra page of the same national month, never follow totalPages.
            url = url.replace("page=1&", "page=2&")
        host = url.split("/")[2]
        if host in blocked:
            print(name, "skipped after refusal or rate limit")
            continue
        row, body = get(name, url, key=credential, token=token, cap=64_000 if token else 1_800_000)
        if row["http"] in (401, 403, 429) or (credential and row["http"] != 200):
            blocked.add(host)
        try:
            summarize(row, body)
        except Exception as exc:  # noqa: BLE001 - keep bounded provider schema errors in the audit ledger
            row.update(result="schema_error", error=type(exc).__name__)
        if token:
            row["id"] += "_page2"
            if row["result"] == "sample" and (row.get("page") or {}).get("page") != 2:
                row["result"] = "schema_error"
            if row["result"] == "html":
                row["result"] = "unexpected_html"
        receipt.append(row)
        print(name, row["http"], row["result"], row.get("records", ""))
        sleep(0.6)
    if receipt:
        path = Path("data/audit") / f"latest-{source}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Redact strings before JSON encoding so quoting and delimiters stay intact.
        def sanitized(value):
            if isinstance(value, dict):
                return {redact(k, key): sanitized(v) for k, v in value.items()}
            if isinstance(value, list):
                return [sanitized(v) for v in value]
            return redact(value, key) if isinstance(value, str) else value

        output = json.dumps(sanitized(receipt), indent=2)
        if source == "mospi-auth" and any(s and s in output for s in
                (token, local_setting("MOSPI_USERNAME"), local_setting("MOSPI_PASSWORD"))):
            raise ValueError("Sensitive content in MoSPI receipt")
        path.write_text(output + "\n", encoding="utf8")
    return receipt
