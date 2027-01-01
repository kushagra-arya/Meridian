"""One WEO SDMX key per request so country-specific metadata accompanies the series."""

import re
from datetime import date

from ..base import Adapter
from ..contracts import check, precision


def attributes(fields, values):
    result = {}
    for field, value in zip(fields, values):
        if value is None or field["id"] not in {
            "PUBLICATION_DATE",
            "UPDATE_DATE",
            "BASE_YEAR",
            "LATEST_ACTUAL_ANNUAL_DATA",
            "START_END_MONTHS_OF_REPORTING_YEAR",
            "SCALE",
            "UNIT",
            "COUNTRY_UPDATE_DATE",
        }:
            continue
        if isinstance(value, int):
            check(value >= 0)
            value = field["values"][value]["id"]
        if isinstance(value, list):
            value = value[0]
        result[field["id"]] = value
    return result


def cutoff_year(label):
    if label is None:
        return None
    if label == "0":
        return 0
    match = re.fullmatch(r"(?:FY)?(\d{4})(?:[/\-](\d{2}|\d{4}))?", label.strip())
    if not match:
        return None
    year = int(match[1])
    if match[2]:
        check(str(year + 1).endswith(match[2]))
    return year


def classify(year, actual, projections):
    if actual is None:
        return "unknown", ("missing_actual_cutoff",)
    if year <= actual:
        return "published", ()
    if year in projections:
        return "projected", ("edition_projection",)
    return "estimate", ("staff_estimate", "projection_split_unconfirmed")


class WEO(Adapter):
    def fetch(self):
        cfg = self.catalogue.settings.weo
        iso, indicator, freq = self.code.split(".")
        check(iso == self.q.country and freq == "A")
        horizon = getattr(self.client,"weo_horizon",cfg.horizon)
        tail = horizon - self.q.start.year + 1
        check(1<=tail<=self.client.policy.max_years)
        url = (
            "https://api.imf.org/external/sdmx/3.0/data/dataflow/IMF.RES/WEO/"
            f"{cfg.flow}/{self.code}?lastNObservations={tail}&attributes=all"
        )
        payload = self.client.get(url)
        data = payload.json()["data"]
        check(len(data["dataSets"]) == len(data["structures"]) == 1)
        ds, schema = data["dataSets"][0], data["structures"][0]
        check(
            ds["structure"] == 0
            and any(link["urn"].endswith(f"=IMF.RES:WEO({cfg.flow})") for link in schema["links"])
        )
        dims = schema["dimensions"]
        keys = dims["series"]
        check([k["id"] for k in keys] == ["COUNTRY", "INDICATOR", "FREQUENCY"])
        check(dims["observation"][0]["id"] == "TIME_PERIOD")
        years = dims["observation"][0]["values"]
        if not ds.get("series"):
            check(not years)
            return
        check(len(ds["series"]) == 1 and len(years) <= tail)
        indices, series = next(iter(ds["series"].items()))
        check(indices == "0:0:0" and all(len(k["values"]) == 1 for k in keys))
        check(".".join(k["values"][0]["id"] for k in keys) == self.code)
        fields = schema["attributes"]
        edition = attributes(fields["dataSet"], ds["attributes"])
        published = edition["PUBLICATION_DATE"]
        precision(published)
        release = "IMF.RES:WEO@" + published
        if edition.get("UPDATE_DATE") and edition["UPDATE_DATE"] != published:
            # A correction is only known on the update, not the initial release day.
            release += "/updated@" + edition["UPDATE_DATE"]
            check(edition["UPDATE_DATE"] > published)
        groups = ds.get("dimensionGroupAttributes", {})
        series_attrs = attributes(fields["series"], series["attributes"])
        details = attributes(fields["dimensionGroup"], groups.get("0:0::", []))
        definition = attributes(fields["dimensionGroup"], groups[":0::"])
        check(series_attrs["SCALE"] == "0" and definition["UNIT"] == "PT")
        calendar = details.get("START_END_MONTHS_OF_REPORTING_YEAR")
        cutoff = details.get("LATEST_ACTUAL_ANNUAL_DATA")
        actual = cutoff_year(cutoff)
        calendar_flag = ()
        if not calendar and indicator == "PCPIPCH" and cutoff:
            if iso == "IND" and cutoff.startswith("FY") and published[:10] == "2026-10-13":
                calendar = "April/March"
                calendar_flag = ("fy_from_edition_note",)
            elif re.fullmatch(r"\d{4}", cutoff):
                calendar = "January/December"
                calendar_flag = ("year_label_only", "reporting_months_absent")
        fiscal = calendar == "April/March" and iso == "IND"
        check(fiscal or calendar == "January/December", "unverified WEO calendar")
        self.metadata(
            provider_dataset="IMF.RES:WEO " + cfg.flow,
            base_year=details.get("BASE_YEAR"),
            period_convention=calendar,
            release_metadata="PUBLICATION_DATE + UPDATE_DATE",
            attribution="IMF World Economic Outlook",
        )
        projections = cfg.projection_years.get(published[:10], {}).get(indicator, [])
        for index, values in sorted(
            series["observations"].items(), key=lambda item: years[int(item[0])]["value"]
        ):
            check(index.isdigit() and isinstance(values, list) and values)
            label = years[int(index)]["value"]
            year = int(label)
            check(year <= horizon, "review new WEO horizon")
            status, flags = classify(year, actual, projections)
            attrs = {
                "latest_actual": cutoff,
                "reporting_months": calendar,
                "country_update": series_attrs.get("COUNTRY_UPDATE_DATE"),
                "publication": published,
                "update": edition.get("UPDATE_DATE"),
                "unit_code": definition["UNIT"],
                "scale": series_attrs["SCALE"],
            }
            self.emit(
                payload,
                date(year, 4 if fiscal else 1, 1),
                label,
                values[0],
                status=status,
                release=release,
                published=edition.get("UPDATE_DATE") or published,
                flags=flags + calendar_flag,
                attributes=attrs,
            )
