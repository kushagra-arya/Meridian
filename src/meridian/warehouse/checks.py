"""Small manual references from official releases. Live comparison is separate and opt-in."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from meridian.backfill.archive import save
from meridian.http import get
from meridian.ingest.contracts import check

# Observation labels, native units and definitions are intentionally explicit.
REFERENCES = [
    (
        "fred.USA.real_gdp",
        "2026-07-01",
        "24663.360",
        "Q3 2026 third estimate, billion chained 2017 USD SAAR, Dec 23",
        "https://fred.stlouisfed.org/series/GDPC1",
    ),
    (
        "fred.USA.cpi_headline",
        "2026-11-01",
        "336.040",
        "November 2026 CPI-U all items, NSA, 1982-84 = 100, BLS Table 1, Dec 10",
        "https://www.bls.gov/news.release/archives/cpi_12102026.htm",
    ),
    (
        "fred.USA.cpi_food",
        "2026-11-01",
        "353.273",
        "November 2026 CPI-U food, NSA, 1982-84 = 100, BLS Table 1, Dec 10",
        "https://www.bls.gov/news.release/archives/cpi_12102026.htm",
    ),
    (
        "fred.USA.wti_spot",
        "2020-04-20",
        "-36.98",
        "Cushing WTI spot, USD/barrel, Apr 20, 2020",
        "https://www.eia.gov/dnav/pet/hist/rwtcd.htm",
    ),
    (
        "mospi-release.IND.real_gdp",
        "2026-07-01",
        "8138585",
        "FY2026-27 Q2, constant 2022-23 INR crore, Nov 30 statement 1 p11",
        "https://www.mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf#page=11",
    ),
    (
        "mospi-release.IND.cpi_headline",
        "2026-11-01",
        "110.43",
        "Nov 2026 provisional Combined CPI, 2024 = 100, Dec 14 Annex I p6",
        "https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf#page=6",
    ),
]


def manual(db, superseded=()):
    results = []
    for sid, start, expected, note, url in REFERENCES:
        matches = db.execute(
            "SELECT value FROM observations WHERE series_id=? AND period_start=?",
            [sid, date.fromisoformat(start)],
        ).fetchall()
        if (sid, start) in superseded:
            check(len(matches) == 1 and matches[0][0] is not None, "lost reference slot")
            results.append(
                {
                    "series_id": sid,
                    "period": start,
                    "expected": expected,
                    "definition": note,
                    "url": url,
                    "matched": matches == [(Decimal(expected),)],
                    "superseded": True,
                }
            )
            continue
        check(matches == [(Decimal(expected),)], "official reference mismatch: " + sid)
        results.append(
            {
                "series_id": sid,
                "period": start,
                "expected": expected,
                "definition": note,
                "url": url,
                "matched": True,
            }
        )
    return results


def live(db, snapshot):
    url = (
        "https://api.worldbank.org/v2/country/IND/indicator/NY.GDP.MKTP.KD.ZG"
        "?source=2&format=json&date=2024&per_page=1&page=1"
    )
    receipt, body = get("04_wdi_ind_growth", url, cap=8192)
    result = {"snapshot_id": snapshot, "request": receipt, "matched": False}
    if body:
        header, rows = json.loads(body, parse_float=str)
        check(len(rows) == 1 and str(header["sourceid"]) == "2" and int(header["total"]) == 1)
        r = rows[0]
        check(
            r["countryiso3code"] == "IND"
            and r["indicator"]["id"] == "NY.GDP.MKTP.KD.ZG"
            and r["date"] == "2024"
        )
        sid = "wdi.IND.real_gdp_growth"
        actual = db.execute(
            "SELECT value FROM observations WHERE series_id=? AND period_start=DATE '2024-01-01'", [sid]
        ).fetchall()
        result.update(
            matched=actual == [(Decimal(r["value"]),)],
            source_value=r["value"],
            series_id=sid,
            period="2024",
            definition="Annual GDP growth, percent, WDI source 2",
            provider_updated=header.get("lastupdated"),
        )
        receipt["result"] = "sample"
    save(Path("reports/04_provider_check.json"), result)
    return result
