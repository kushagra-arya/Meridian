"""Observed comparisons and transparent accounting experiments over one verified edition."""

from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from meridian.ingest.contracts import shift_month

from .contracts import Data, Envelope
from .data import DB, Country
from .prices import INDEX
from .runtime import reply

router = APIRouter()
GDP = {"USA": "fred.USA.real_gdp.yoy", "IND": "mospi.IND.real_gdp_2022_23_current.yoy"}
OUTPUT = {
    "USA": "fred.USA.industrial_production",
    "IND": "mospi.IND.iip_overall_2022_23",
}


class Assumptions(Data):
    # Illustrations only. None of these settings is a historical observation.
    years: Literal[1, 3, 5] = 5
    pay_raise: float = Field(default=4, ge=-10, le=25)
    spending: float = Field(default=80, ge=30, le=100)
    nominal_growth: float = Field(default=5, ge=-5, le=15)
    balance_shift: float = Field(default=1, ge=-5, le=5)


class PeriodPair(Data):
    period: date
    first: float | None
    second: float | None


class Budget(Data):
    months: list[PeriodPair]
    break_even_raise: float
    shortfalls: int
    observed_months: int


class DebtPaths(Data):
    years: list[PeriodPair]
    balance: float
    stabilising_balance: float
    edition: str | None
    freshness: str


class Perspectives(Data):
    country: Country
    assumptions: Assumptions
    budget: Budget | None
    industry: list[PeriodPair]
    per_person: list[PeriodPair]
    debt: DebtPaths | None
    series: dict[str, str]


def budget_path(prices: dict[date, float], a: Assumptions):
    if not prices:
        return None
    end = max(prices)
    start = shift_month(end, -12 * a.years)
    if prices.get(start, 0) <= 0 or prices[end] <= 0:
        return None
    path = []
    for i in range(12 * a.years + 1):
        month = shift_month(start, i)
        income = 100 * (1 + a.pay_raise / 100) ** (i // 12)
        cost = (
            a.spending * prices[month] / prices[start]
            if prices.get(month, 0) > 0
            else None
        )
        path.append(PeriodPair(period=month, first=income, second=cost))
    return Budget(
        months=path,
        break_even_raise=100 * ((prices[end] / prices[start]) ** (1 / a.years) - 1),
        shortfalls=sum(
            p.second is not None and p.second > p.first + 1e-9 for p in path
        ),
        observed_months=sum(p.second is not None for p in path),
    )


def industry_panel(gdp: dict[date, float], production: dict[date, float]):
    """Compare three-month averages in the same quarter a year apart. No partial quarters."""

    def total(d):
        values = [production.get(shift_month(d, i)) for i in range(3)]
        return sum(values) if all(v is not None and v > 0 for v in values) else None

    if not gdp or not production:
        return []
    start = max(min(gdp), shift_month(min(production), 12))
    start = shift_month(start, (1 - start.month) % 3)
    stop = min(max(gdp), shift_month(max(production), -2))
    rows = []
    while start <= stop:
        now, prior = total(start), total(shift_month(start, -12))
        growth = 100 * (now / prior - 1) if now and prior else None
        rows.append(PeriodPair(period=start, first=gdp.get(start), second=growth))
        start = shift_month(start, 3)
    return rows


def per_person_panel(growth, per_person):
    """Use WDI year labels and the registered constant-dollar per capita series."""
    rates = {d.year: v for d, v in growth.items()}
    levels = {d.year: v for d, v in per_person.items()}
    if not rates or not levels:
        return []
    result = []
    for year in range(
        max(min(rates), min(levels) + 1), min(max(rates), max(levels)) + 1
    ):
        current, prior = levels.get(year), levels.get(year - 1)
        change = (
            100 * (current / prior - 1)
            if current and prior and min(current, prior) > 0
            else None
        )
        result.append(
            PeriodPair(period=date(year, 1, 1), first=rates.get(year), second=change)
        )
    return result


def debt_path(anchor, debt, balance, a, edition, freshness):
    """Debt rolls forward with nominal GDP and net lending, ignoring stock-flow adjustments."""
    factor = 1 + a.nominal_growth / 100
    base = changed = debt
    years = [PeriodPair(period=anchor, first=base, second=changed)]
    for step in range(1, 6):
        base = base / factor - balance
        changed = changed / factor - (balance + a.balance_shift)
        years.append(
            PeriodPair(
                period=shift_month(anchor, step * 12), first=base, second=changed
            )
        )
    return DebtPaths(
        years=years,
        balance=balance,
        stabilising_balance=debt / factor - debt,
        edition=edition,
        freshness=freshness,
    )


def build_perspectives(s, c, a):
    ids = {
        "prices": INDEX[c],
        "gdp": GDP[c],
        "industry": OUTPUT[c],
        "annual": f"wdi.{c}.real_gdp_growth",
        "per_person": f"wdi.{c}.real_gdp_per_capita",
        "debt": f"imf.{c}.general_gov_gross_debt",
        "balance": f"imf.{c}.general_gov_net_lending",
    }
    data = {}
    for name, sid in ids.items():
        if sid not in s.coverage:
            data[name] = {}
            continue
        rows = s.db._series(c, sid, end=s.day).rows
        data[name] = {
            r.period_start: r
            for r in rows
            if r.usable
            and (name not in ("debt", "balance") or r.record_class == "published")
        }

    def values(key):
        return {d: float(r.value) for d, r in data[key].items()}

    debt = None
    for anchor in sorted(data["debt"].keys() & data["balance"].keys(), reverse=True):
        level, flow = data["debt"][anchor], data["balance"][anchor]
        if (
            level.period_end != flow.period_end
            or not level.source_release_id
            or level.source_release_id != flow.source_release_id
        ):
            continue
        states = [s.coverage[ids[k]].freshness for k in ("debt", "balance")]
        debt = debt_path(
            anchor,
            float(level.value),
            float(flow.value),
            a,
            level.source_release_id,
            "stale" if "stale" in states else states[0],
        )
        break
    return Perspectives(
        country=c,
        assumptions=a,
        series=ids,
        budget=budget_path(values("prices"), a),
        industry=industry_panel(values("gdp"), values("industry")),
        per_person=per_person_panel(values("annual"), values("per_person")),
        debt=debt,
    )


@router.get("/perspectives")
def perspectives(
    s: DB,
    country: Country,
    years: int = 5,
    pay_raise: float = 4,
    spending: float = 80,
    nominal_growth: float = 5,
    balance_shift: float = 1,
) -> Envelope[Perspectives]:
    a = Assumptions(
        years=years,
        pay_raise=pay_raise,
        spending=spending,
        nominal_growth=nominal_growth,
        balance_shift=balance_shift,
    )
    data = build_perspectives(s, country, a)
    complete = all((data.budget, data.debt, data.industry, data.per_person))
    return reply(
        s, data, "ready" if complete and data.debt.freshness != "stale" else "partial"
    )
