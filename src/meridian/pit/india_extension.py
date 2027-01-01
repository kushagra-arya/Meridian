"""Collect only reviewed national-series IDs in bounded yearly slices."""

import csv
import io
import json
from calendar import month_name
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import sleep
from urllib.parse import urlencode

from meridian.backfill.archive import atomic, read, save, writer
from meridian.http import get
from meridian.ingest.contracts import check, digest, identity, now, shift_month

from .readiness import coverage, eligibility

ROOT = Path("data/coverage/india")
SOURCE = "https://api.mospi.gov.in"
DOC = "https://github.com/nso-india/esankhyiki-mcp"
IDS = {
    "cpi": "mospi.IND.cpi_headline_2024_linked",
    "iip": "mospi.IND.iip_overall_2022_23",
    "gdp": "mospi.IND.real_gdp_2022_23_current",
}


def unpack(body, year):
    data = json.loads(body, parse_float=str)
    check(data["statusCode"] is True and isinstance(data["data"], list))
    rows = data["data"]
    meta = data.get("meta_data")
    if rows:
        check(meta["page"] == 1 and meta["totalPages"] == 1 and meta["totalRecords"] == len(rows) <= 12)
    else:
        check(not meta or meta["totalRecords"] == 0)
    check(all(str(o["year"]) == str(year) for o in rows))
    return rows


def record(kind, raw, req, year):
    if kind == "gdp":
        start_year = int(year.split("-")[0])
        q = raw["quarter"]
        check(
            raw["base_year"] == "2022-23"
            and raw["indicator"] == "Gross Domestic Product"
            and raw["frequency"] == "Quarterly"
            and raw["series"] == "Current"
            and raw["unit"] == "\u20b9 Crore"
            and q in ("Q1", "Q2", "Q3", "Q4")
        )
        start = shift_month(date(start_year, 4, 1), 3 * (int(q[-1]) - 1))
        label = f"FY{year} {q}"
        val = raw["constant_price"]
        unit = "INR crore, constant 2022-23 prices"
        version = "Current"
        base = "2022-23"
    else:
        start = date(int(year), list(month_name).index(raw["month"]), 1)
        label = raw["month"] + " " + str(year)
        val = raw["index"]
        if kind == "cpi":
            check(
                raw["base_year"] == "2024" and raw["state"] == "All India" and raw["sector"] == "Combined"
            )
            check(
                raw["division"] == "CPI (General)"
                and not any(raw[k] for k in ("group", "class", "sub_class", "item", "code"))
            )
            version = "Back" if int(year) <= 2024 else "Current"
            check(version == raw["series"])
            unit = "index 2024=100"
            base = "2024"
        else:
            check(
                raw["base_year"] == "2022-23"
                and raw["type"] == raw["category"] == "General"
                and not raw["sub_category"]
            )
            unit = "index 2022-23=100"
            base = "2022-23"
            version = "General"
    number = Decimal(val)
    check(number.is_finite() and number > 0)
    return {
        "series_id": IDS[kind],
        "period_start": str(start),
        "period_label_native": label,
        "version": version,
        "base_year": base,
        "value_native": val,
        "unit": unit,
        "availability_basis": "local_first_seen",
        "observed_at": req["retrieved_utc"],
        "documented_release": None,
        "status": "provider_latest",
        "raw_payload_id": req["sha256_read"],
        "request_url": req["url"],
        "source_row": raw,
    }


def history(kind, rows):
    return {
        date.fromisoformat(r["period_start"]): Decimal(r["value_native"])
        for r in rows
        if r["series_id"] == IDS[kind]
    }


def yoy(points):
    return {
        p: (x / points[shift_month(p, -12)] - 1) * 100
        for p, x in points.items()
        if shift_month(p, -12) in points
    }


def measure(rows):
    results = {}
    for kind, series_id in IDS.items():
        points = history(kind, rows)
        check(points)
        extent = coverage(set(points), set(points), 3 if kind == "gdp" else 1)
        valid = yoy(points)
        grid = {d for d in points if d >= shift_month(min(points), 12)}
        results[kind] = {
            "id": series_id,
            "levels": extent,
            "yoy": coverage(grid, set(valid), 3 if kind == "gdp" else 1),
        }
    gdp = yoy(history("gdp", rows))
    iip = yoy(history("iip", rows))
    results["india_gdp_nowcast"] = [
        {
            "month": stage,
            "aligned_quarters": sum(shift_month(q, stage - 2) in iip for q in gdp),
            "minimum_prior_quarters": 60,
            "minimum_holdouts": 12,
            "status": "BLOCKED",
        }
        for stage in (1, 2, 3)
    ]
    policy = {"train": 120, "recent": 12}
    cpi = yoy(history("cpi", rows))
    results["india_cpi_forecast"] = []
    for h in (1, 3, 6):
        origins = eligibility(cpi, {}, "cpi_forecast", h, policy)
        old_only = {d: v for d, v in cpi.items() if d < date(2025, 1, 1)}
        pure_new = {d: v for d, v in cpi.items() if d >= date(2026, 1, 1)}
        results["india_cpi_forecast"].append(
            {
                "horizon": h,
                "eligible": len(origins),
                "last_origin": origins[-1][0] if origins else None,
                "last_target_period": origins[-1][1] if origins else None,
                "minimum_holdouts": 24,
                "verified_origins": 0,
                "linked_history_only_origins": len(eligibility(old_only, {}, "cpi_forecast", h, policy)),
                "current_basket_only_origins": len(eligibility(pure_new, {}, "cpi_forecast", h, policy)),
                "status": "READY_PSEUDO_REALTIME" if len(origins) >= 24 else "BLOCKED",
            }
        )
    return results


def requests():
    for year in range(2013, 2027):
        yield (
            "cpi",
            year,
            "cpi/getCPIData",
            {
                "base_year": 2024,
                "series": "Back" if year <= 2024 else "Current",
                "year": year,
                "state_code": 1,
                "sector_code": 3,
                "division_code": 0,
            },
        )
    for year in range(2022, 2027):
        yield (
            "iip",
            year,
            "iip/getIipData",
            {"base_year": "2022-23", "frequency": "Monthly", "year": year, "type": "General"},
        )
        fy = f"{year}-{(year + 1) % 100:02}"
        yield (
            "gdp",
            fy,
            "nas/getNASData",
            {
                "base_year": "2022-23",
                "series": "Current",
                "year": fy,
                "frequency_code": "Quarterly",
                "indicator_code": 5,
            },
        )


def collect():
    rows = []
    receipts = []
    calls = 0
    with writer(ROOT):
        for kind, year, path, params in requests():
            url = f"{SOURCE}/api/{path}?" + urlencode(dict(params, Format="JSON", limit=20, page=1))
            file = ROOT / (identity(url) + ".json")
            if file.exists():
                cached = read(file)
                req, part = cached["receipt"], cached["rows"]
                check(req["url"] == url and req["http"] == 200)
                check(part == [record(kind, x["source_row"], req, year) for x in part])
            else:
                check(calls < 24)
                sleep(0.5)
                calls += 1
                req, body = get(kind, url, cap=32000)
                if req["http"] != 200 or not body:
                    save(ROOT / (identity(url) + ".failure.json"), req)
                    raise ValueError("MoSPI bounded request failed")
                part = [record(kind, x, req, year) for x in unpack(body, year)]
                save(file, {"receipt": req, "rows": part})
            receipts.append({**req, "rows": len(part), "kind": kind})
            rows.extend(part)
        check(len(rows) == len({(x["series_id"], x["period_start"]) for x in rows}))
        # Independent cells in the published November CPI, October IIP and Q2 GDP statements.
        refs = (
            ("cpi", "2026-11-01", "110.43"),
            ("cpi", "2025-01-01", "101.67"),
            ("iip", "2026-10-01", "126.3"),
            ("iip", "2025-10-01", "111.6"),
            ("gdp", "2026-07-01", "8138585"),
        )
        for kind, period, expected in refs:
            check(
                history(kind, rows)[date.fromisoformat(period)] == Decimal(expected),
                "official reference no longer matches",
            )
        stats = measure(rows)
        save(
            ROOT / "selected.json",
            {
                "rows": rows,
                "receipts": receipts,
                "stats": stats,
                "checked_at": now(),
                "slices": {
                    identity(req["url"]): digest((ROOT / (identity(req["url"]) + ".json")).read_bytes())
                    for req in receipts
                },
            },
        )
        save(
            Path("reports/07_india_evidence.json"),
            {
                "requests": len(receipts),
                "response_bytes": sum(x["bytes_read"] for x in receipts),
                "documentation": DOC,
                "stats": stats,
                "checked_cells": [{"kind": k, "period": p} for k, p, _ in refs],
                "receipts": receipts,
            },
        )
        # Keep source values local. The public catalogue supplement records the exact selections.
        f = io.StringIO(newline="")
        fields = (
            "series_id",
            "period_start",
            "period_label_native",
            "version",
            "base_year",
            "unit",
            "availability_basis",
            "observed_at",
            "raw_payload_id",
            "request_url",
        )
        w = csv.DictWriter(f, fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["series_id"], r["period_start"])))
        atomic(Path("reports/07_india_periods.csv"), f.getvalue().encode())
    return stats


def read_india(kind):
    """Read only the validated latest-revised archive. No invented historical availability."""
    check(kind in IDS)
    manifest = read(ROOT / "selected.json")
    rows = []
    for stem, checksum in manifest["slices"].items():
        content = (ROOT / (stem + ".json")).read_bytes()
        check(digest(content) == checksum, "changed selected India input")
        rows.extend(json.loads(content)["rows"])
    key = lambda row: (row["series_id"], row["period_start"])
    check(sorted(rows, key=key) == sorted(manifest["rows"], key=key), "India selection mismatch")
    return sorted((row for row in rows if row["series_id"] == IDS[kind]), key=lambda r: r["period_start"])


if __name__ == "__main__":
    print(json.dumps(collect(), default=str))
