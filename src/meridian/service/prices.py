"""Fixed cash purchasing power in local currency, using one registered CPI series."""

from datetime import date
from typing import Literal

from fastapi import APIRouter

from meridian.ingest.contracts import shift_month

from .contracts import Data, Envelope
from .data import DB, Country
from .runtime import reply

router = APIRouter()
INDEX = {"USA": "fred.USA.cpi_headline", "IND": "mospi.IND.cpi_headline_2024_linked"}


class PowerMonth(Data):
    period: date
    buying_power: float | None


class PurchasingPower(Data):
    series_id: str
    attribution: str
    currency: str
    basket_cost: float | None
    months: tuple[PowerMonth, ...]


def power(s, country, end, years):
    if end.day != 1 or not 1906 <= end.year <= s.day.year or end > s.day:
        raise ValueError("Use an observed month")
    start = shift_month(end, -12 * years)
    series = s.db._series(country, INDEX[country], frequency="M", start=start, end=end)
    levels = {
        r.period_start: r.value
        for r in series.rows
        if r.usable and not r.is_partial and r.value is not None and r.value > 0
    }
    if start not in levels:
        return None
    base = levels[start]
    return PurchasingPower(
        series_id=series.definition.series_id,
        attribution=series.definition.attribution,
        currency="USD" if country == "USA" else "INR",
        basket_cost=100 * levels[end] / base if end in levels else None,
        months=tuple(
            PowerMonth(
                period=m, buying_power=100 * base / levels[m] if m in levels else None
            )
            for m in (shift_month(start, n) for n in range(12 * years + 1))
        ),
    )


@router.get("/inflation/purchasing-power")
def purchasing_power(
    s: DB, country: Country, end: date, years: Literal["1", "3", "5"] = "5"
) -> Envelope[PurchasingPower]:
    result = power(s, country, end, int(years))
    state = (
        "missing"
        if not result
        else "partial"
        if any(m.buying_power is None for m in result.months)
        else "ready"
    )
    return reply(s, result, state)
