"""Collect bounded descriptive CPI histories for the India CPI basket."""

import csv
import json
from calendar import month_name
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import sleep
from urllib.parse import urlencode

from meridian.backfill.archive import save, writer
from meridian.http import get
from meridian.ingest.contracts import check, identity

ROOT = Path("data/coverage/inflation")
MOSPI = "https://api.mospi.gov.in/api/cpi/getCPIData"


def fetch(url, cap):
    receipt, body = get("inflation_history", url, cap=cap)
    check(
        receipt["http"] == 200 and body,
        f"Provider request failed with HTTP {receipt['http']}",
    )
    return receipt, body


def point(month, number):
    period = date.fromisoformat(month + "-01")
    value = Decimal(number)
    check(value.is_finite() and value > -100, "Invalid inflation rate")
    return {"period": str(period), "value": str(value)}


def series(country, name, source, definition, code, receipt, points):
    rows = sorted(points, key=lambda row: row["period"])
    check(
        rows and len({row["period"] for row in rows}) == len(rows),
        "Empty or duplicate series",
    )
    return {
        "country": country,
        "name": name,
        "source": source,
        "definition": definition,
        "code": code,
        "points": rows,
        "receipts": [receipt],
    }


def collect_india():
    codes = {f"{n:02}" for n in (*range(1, 12), 13)}
    receipts, by_code, names = [], {}, {}
    for month in range(1, 12):
        params = {
            "base_year": 2024,
            "series": "Current",
            "year": 2026,
            "month_code": month,
            "state_code": 1,
            "sector_code": 3,
            "division_code": ",".join(map(str, range(1, 13))),
            "Format": "JSON",
            "limit": 20,
            "page": 1,
        }
        receipt, body = fetch(f"{MOSPI}?{urlencode(params)}", 32_000)
        response = json.loads(body)
        check(response["statusCode"] is True and response["meta_data"]["page"] == 1)
        aggregates = [
            row
            for row in response["data"]
            if row["code"] in codes
            and not any(row[key] for key in ("item", "group", "class", "sub_class"))
        ]
        check(
            len(aggregates) == len(codes)
            and {row["code"] for row in aggregates} == codes
        )
        for aggregate in aggregates:
            check(
                all(
                    aggregate[key] == value
                    for key, value in {
                        "base_year": "2024",
                        "series": "Current",
                        "year": "2026",
                        "month": month_name[month],
                        "state": "All India",
                        "sector": "Combined",
                    }.items()
                )
            )
            code = aggregate["code"]
            check(
                names.setdefault(code, aggregate["division"]) == aggregate["division"]
            )
            by_code.setdefault(code, []).append(
                point(f"2026-{month:02}", aggregate["inflation"])
            )
        receipts.append(receipt)
        sleep(0.6)
    with Path("config/cpi_release_cells.csv").open(encoding="utf8") as stream:
        november = {
            row["code"]: Decimal(row["yoy"])
            for row in csv.DictReader(stream)
            if row["country"] == "IND"
            and row["month"] == "2026-11"
            and row["code"] in codes
        }
    check(november.keys() == codes)
    for code, points in sorted(by_code.items()):
        conflicts = []
        if Decimal(points[-1]["value"]) != november[code]:
            check(
                code == "10"
                and points[-1]["value"] == "3.86"
                and november[code] == Decimal("4.28"),
                f"Unreviewed November discrepancy for division {code}",
            )
            excluded = points.pop()
            conflicts.append(
                {
                    "period": excluded["period"],
                    "value": excluded["value"],
                    "release_value": str(november[code]),
                }
            )
        result = series(
            "IND",
            names[code],
            "MoSPI NSO",
            "All India Combined · 2024 basket · monthly YoY",
            code,
            receipts[0],
            points,
        )
        result["receipts"] = receipts
        result["conflicts"] = conflicts
        yield result


def main():
    with writer(ROOT):
        data = {"schema_version": 1, "series": list(collect_india())}
        key = identity(data)
        save(ROOT / f"{key}.json", data)
        save(ROOT / "CURRENT.json", {"digest": key})
    for item in data["series"]:
        rows = item["points"]
        print(
            item["country"],
            item["name"],
            len(rows),
            rows[0]["period"],
            rows[-1]["period"],
        )


if __name__ == "__main__":
    main()
