"""Bounded ALFRED collection and calendar-exact coverage checks for US GDP."""

import csv
import io
import json
from datetime import date, timedelta
from decimal import Decimal
from itertools import batched
from pathlib import Path
from time import sleep
from urllib.parse import parse_qs, urlencode, urlsplit

import yaml

from meridian.backfill.archive import atomic, read, save, writer
from meridian.http import fred_key, get
from meridian.ingest.contracts import check, digest, identity, now, shift_month

CONFIG = Path("config/vintage_extension.yaml")
ROOT = Path("data/coverage/us")
BASE = "https://api.stlouisfed.org/fred/series"
FREQUENCIES = {"GDPC1": "Q", "PAYEMS": "M", "INDPRO": "M", "RSAFS": "M"}
FRED_UNITS = {"PAYEMS": "Thousands of Persons", "RSAFS": "Millions of Dollars"}


def configs():
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf8"))
    releases = {
        date.fromisoformat(q): (date.fromisoformat(v[0]), cfg["calendars"][v[1]])
        for q, v in cfg["releases"].items()
    }
    return cfg, releases


def numeric(v):
    if v is None or v == ".":
        return None
    number = Decimal(v)
    check(number.is_finite())
    return number


def metalook(metadata, day, code):
    date_text = str(day)
    items = [m for m in metadata if m["realtime_start"] <= date_text <= m["realtime_end"]]
    check(len(items) == 1, "historical metadata coverage")
    m = items[0]
    check(m["id"] == code and m["frequency_short"] == FREQUENCIES[code])
    check(m["seasonal_adjustment_short"] == ("SAAR" if code == "GDPC1" else "SA"))
    import re

    if code == "GDPC1":
        check(re.fullmatch(r"Billions of Chained \d{4} Dollars", m["units"]))
    elif code == "INDPRO":
        check(re.fullmatch(r"Index \d{4}=100", m["units"]))
    else:
        check(m["units"] == FRED_UNITS[code])
    return m


def decode(doc, cutoffs, code, start):
    check(doc["output_type"] == 2 and doc["units"] == "lin" and doc["offset"] == 0)
    check(doc["realtime_start"] == str(min(cutoffs)) and doc["realtime_end"] == str(max(cutoffs)))
    check(doc["order_by"] == "observation_date" and doc["sort_order"] == "asc")
    check(doc["count"] == len(doc["observations"]))
    fields = {f"{code}_{d:%Y%m%d}": d for d in cutoffs}
    out = {d: {} for d in cutoffs}
    seen = set()
    for o in doc["observations"]:
        p = date.fromisoformat(o["date"])
        check(start <= p <= max(cutoffs) and p.day == 1 and p not in seen)
        if code == "GDPC1":
            check(p.month in (1, 4, 7, 10))
        seen.add(p)
        for k, v in o.items():
            if k == "date":
                continue
            check(k in fields, "unexpected vintage column")
            cutoff = fields[k]
            end = shift_month(p, 3 if code == "GDPC1" else 1) - timedelta(days=1)
            if end <= cutoff:
                out[cutoff][p] = numeric(v)
    check(all(out.values()), "empty vintage selection")
    return out


class Batch:
    def __init__(self, cfg, offline=False):
        self.cfg = cfg
        self.offline = offline
        self.attempts = 0
        self.bytes = 0
        self.inputs = {}

    def request(self, code, endpoint, **params):
        url = BASE + endpoint + "?" + urlencode(dict(series_id=code, file_type="json", **params))
        stem = identity(url)
        bodyfile = ROOT / (stem + ".bin")
        info = ROOT / (stem + ".json")
        if info.is_file():
            row = read(info)
            body = bodyfile.read_bytes()
            check(row["sha256_read"] == digest(body) and row["http"] == 200)
        else:
            check(not self.offline, "verified cache is incomplete")
            check(self.attempts < self.cfg["max_requests"])
            key = fred_key()
            check(key, "missing local FRED key")
            self.attempts += 1
            sleep(0.8)
            row, body = get(code, url, key=key, cap=512000)
            if row["http"] != 200 or not body:
                save(ROOT / (stem + ".failure.json"), row)
                raise ValueError(f"bounded provider request failed ({row['http']})")
            check(key.encode() not in body, "credential in response")
            self.bytes += len(body)
            atomic(bodyfile, body)
            save(info, row)
        self.inputs[stem] = row
        return json.loads(body)

    def panel(self, code, days):
        meta = self.request(code, "", realtime_start=min(days), realtime_end=max(days))["seriess"]
        dates = sorted(days)
        start = date.fromisoformat(self.cfg["start"])
        out = {}
        for chunk in batched(dates, 10):
            doc = self.request(
                code,
                "/observations",
                vintage_dates=",".join(map(str, chunk)),
                output_type=2,
                observation_start=start,
                observation_end=max(chunk),
                limit=1000,
                sort_order="asc",
            )
            for d, series in decode(doc, chunk, code, start).items():
                out[d] = (metalook(meta, d, code), series)
        return out

    def vintage_days(self):
        data = self.request(
            "GDPC1", "/vintagedates", realtime_start="2022-01-01", realtime_end="2026-12-26", limit=1000
        )
        check(data["offset"] == 0 and data["count"] == len(data["vintage_dates"]))
        return set(map(date.fromisoformat, data["vintage_dates"]))


def growth(data, period):
    old, new = data.get(shift_month(period, -12)), data.get(period)
    return (new / old - 1) * 100 if old is not None and new is not None and old > 0 and new > 0 else None


def evaluate(releases, panels, provider_days):
    rows = []
    for q, (release, source) in sorted(releases.items()):
        meta, outcome = panels["GDPC1"][release]
        ready = release in provider_days
        prior_end = release - timedelta(days=1)
        # The target quarter must have been absent from the provider on the preceding information day.
        no_early = panels["GDPC1"][prior_end][1].get(q) is None
        target = growth(outcome, q) if ready and no_early else None
        for stage in range(1, 4):
            day = shift_month(q, stage) - timedelta(days=1)
            gdp, g = panels["GDPC1"][day]
            _, pay = panels["PAYEMS"][day]

            def pair(period, gdp_values=g, payroll_values=pay, month=stage):
                return (
                    growth(gdp_values, period) is not None
                    and growth(payroll_values, shift_month(period, month - 2)) is not None
                )

            # For each evaluation origin the training history is rebuilt from that origin's
            # GDP and payroll vintage, including only completed past quarters.
            training = sorted(d for d in g if d < q and pair(d))
            recent = all(pair(shift_month(q, -3 * j)) for j in range(1, 5))
            signal = growth(pay, shift_month(q, stage - 2))
            optional = {}
            for code in ("INDPRO", "RSAFS"):
                optional[code] = (
                    code in panels and growth(panels[code][day][1], shift_month(q, stage - 2)) is not None
                )
            rows.append(
                {
                    "quarter": q,
                    "month": stage,
                    "cutoff": day,
                    "release": release,
                    "bea_source": source,
                    "release_in_provider_calendar": ready,
                    "target_absent_previous_day": no_early,
                    "target_yoy": target,
                    "target_level": outcome.get(q) if target is not None else None,
                    "target_year_earlier": outcome.get(shift_month(q, -12))
                    if target is not None
                    else None,
                    "early_outcome_visible": g.get(q) is not None,
                    "feature_units": gdp["units"],
                    "target_units": meta["units"],
                    "prior_aligned_quarters": len(training),
                    "four_recent": recent,
                    "payroll_yoy": signal,
                    "indpro_available": optional["INDPRO"],
                    "retail_available": optional["RSAFS"],
                    "eligible": (
                        target is not None
                        and g.get(q) is None
                        and day < release
                        and signal is not None
                        and recent
                        and len(training) >= 60
                    ),
                }
            )
    return rows


def collect(pilot=False):
    cfg, releases = configs()
    if pilot:
        releases = {
            q: r for q, r in releases.items() if str(q) in ("2022-01-01", "2023-07-01", "2026-07-01")
        }
    days = {shift_month(q, i) - timedelta(days=1) for q in releases for i in range(1, 4)}
    release_days = {v[0] for v in releases.values()}
    day_before = {d - timedelta(days=1) for d in release_days}
    with writer(ROOT):
        batch = Batch(cfg)
        vintages = batch.vintage_days()
        panels = {
            "GDPC1": batch.panel("GDPC1", days | release_days | day_before),
            "PAYEMS": batch.panel("PAYEMS", days),
        }
        if not pilot:
            check(
                all(read(ROOT / "pilot.json")["summary"]["eligible_by_month"].values()),
                "pilot evidence must establish scoring",
            )
            for code in ("INDPRO", "RSAFS"):
                panels[code] = batch.panel(code, days)
        rows = evaluate(releases, panels, vintages)
        summary = {
            "eligible_by_month": {
                str(i): sum(r["eligible"] and r["month"] == i for r in rows) for i in range(1, 4)
            },
            "quarters": len(releases),
            "capture_dates": len(days),
            "scored_quarters": len({r["quarter"] for r in rows if r["target_yoy"] is not None}),
            "live_requests": batch.attempts,
            "response_bytes": batch.bytes,
            "distinct_receipts": len(batch.inputs),
            "run_at": now(),
        }
        if pilot:
            check(all(summary["eligible_by_month"].values()), "pilot did not establish scoring")
        save(
            ROOT / ("pilot.json" if pilot else "evaluation.json"),
            {"summary": summary, "observations": rows, "inputs": batch.inputs},
        )
        # Reference periods, eligibility and counts can be shared without distributing observations.
        output = io.StringIO(newline="")
        public = [
            {
                k: str(v) if v is not None else ""
                for k, v in r.items()
                if k not in ("target_yoy", "target_level", "target_year_earlier", "payroll_yoy")
            }
            for r in rows
        ]
        out = csv.DictWriter(output, fieldnames=list(public[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(public)
        atomic(
            Path("reports") / ("07_us_pilot.csv" if pilot else "07_us_vintage_origins.csv"),
            output.getvalue().encode("utf8"),
        )
    return summary


def read_us_panel(code, day):
    """Read an exact sampled information date from verified local response bytes."""
    check(code in FREQUENCIES)
    cutoff = date.fromisoformat(day)
    manifest = read(ROOT / "evaluation.json")
    docs = []
    for stem, row in manifest["inputs"].items():
        parsed = urlsplit(row["url"])
        params = parse_qs(parsed.query)
        if params.get("series_id") != [code]:
            continue
        if not (
            parsed.path == "/fred/series"
            or (
                parsed.path == "/fred/series/observations"
                and day in params.get("vintage_dates", [""])[0].split(",")
            )
        ):
            continue
        content = (ROOT / (stem + ".bin")).read_bytes()
        check(row["http"] == 200 and digest(content) == row["sha256_read"])
        docs.append((parsed.path, params, json.loads(content), row))
    check(len(docs) == 2, "information date not sampled")
    _, _, metadata, _ = next(d for d in docs if d[0] == "/fred/series")
    _, params, data, receipt = next(d for d in docs if d[0].endswith("/observations"))
    days = list(map(date.fromisoformat, params["vintage_dates"][0].split(",")))
    values = decode(data, days, code, date.fromisoformat(params["observation_start"][0]))[cutoff]
    return {
        "information_date": day,
        "metadata": metalook(metadata["seriess"], cutoff, code),
        "values": values,
        "receipt": receipt,
    }


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true")
    print(json.dumps(collect(p.parse_args().pilot), default=str))
