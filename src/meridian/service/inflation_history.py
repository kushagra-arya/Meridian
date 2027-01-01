"""Read a verified descriptive supplement independently of the model snapshot."""

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from meridian.backfill.archive import read
from meridian.ingest.contracts import check, identity

from .contracts import Data

ROOT = Path("data/coverage/inflation")
HISTORY_POINTER = ROOT / "CURRENT.json"


class InflationPoint(Data):
    period: date
    value: Decimal


class InflationConflict(InflationPoint):
    release_value: Decimal


class InflationHistory(Data):
    name: str
    source: str
    definition: str
    code: str
    retrieved_at: datetime
    source_url: str
    points: list[InflationPoint]
    conflicts: list[InflationConflict]


def load_history():
    if not HISTORY_POINTER.is_file():
        return {}
    key = read(HISTORY_POINTER)["digest"]
    check(isinstance(key, str) and bool(re.fullmatch(r"[a-f0-9]{64}", key)))
    path = ROOT / f"{key}.json"
    check(path.stat().st_size <= 2_000_000)
    data = read(path)
    check(
        data["schema_version"] == 1 and identity(data) == key, "Invalid CPI supplement"
    )
    countries = {}
    for row in data["series"]:
        if row["country"] != "IND":
            continue
        check(row["source"] == "MoSPI NSO")
        receipts = row["receipts"]
        check(
            receipts
            and all(
                receipt["http"] == 200 and receipt["sha256_read"]
                for receipt in receipts
            )
        )
        response = InflationHistory(
            name=row["name"],
            source=row["source"],
            definition=row["definition"],
            code=row["code"],
            retrieved_at=max(receipt["retrieved_utc"] for receipt in receipts),
            source_url=receipts[0]["url"],
            points=row["points"],
            conflicts=row.get("conflicts", []),
        )
        check(
            0 < len(response.points) <= 120
            and sorted({point.period for point in response.points})
            == [point.period for point in response.points]
        )
        countries.setdefault(row["country"], []).append(response)
    return countries
