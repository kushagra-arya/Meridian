"""Trailing features on exact calendar slots of one information set."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import StatisticsError, correlation, mean, stdev

from meridian.ingest.contracts import check, shift_month
from meridian.warehouse.derive import ratio

from .reader import day, integer
from .types import Context, Reading, Series

MONTHS = {"M": 1, "Q": 3, "A": 12}
DAYS = {"D": 1, "W": 7, "fortnightly": 14}
RATES = {"percent_rate", "percent_change", "percent_of_gdp"}
LEVELS = {"level", "annualised_level", "index"}


@dataclass(frozen=True, slots=True)
class Statistic:
    period: date
    window_start: date
    n: int
    mean: Decimal | None
    sample_sd: Decimal | None
    percentile: Decimal | None
    z_score: Decimal | None


@dataclass(frozen=True, slots=True)
class Correlation:
    period: date
    window_start: date
    n: int
    coefficient: float | None


@dataclass(frozen=True, slots=True)
class Features:
    inputs: tuple[Context, ...]
    method: str
    window: int
    minimum: int
    rows: tuple[Statistic | Correlation, ...]
    lag: int = 0


@dataclass(frozen=True, slots=True)
class Rebased:
    inputs: tuple[Context, ...]
    base_period: date
    rows: tuple[tuple[date, tuple[Decimal | None, ...]], ...]
    unit: str = "index, common start = 100"


def shift(t, freq, periods):
    if freq in MONTHS:
        return shift_month(t, MONTHS[freq] * periods)
    return t + timedelta(days=DAYS[freq] * periods)


def _index(s):
    check(
        isinstance(s, Series) and s.offset == 0 and s.total == len(s.rows),
        "use a complete date slice, not a page or outlook",
    )
    keys = [r.period_start for r in s.rows]
    check(sorted(set(keys)) == keys, "unordered or duplicate economic periods")
    check(
        all(
            r.record_class not in {"staff_estimate", "projection", "forward_estimate"}
            and r.status != "projected"
            for r in s.rows
        ),
        "outlook in observed series",
    )
    return {r.period_start: r for r in s.rows if r.usable}


def _calendar(s):
    convention = s.definition.period_convention
    if convention in {"India calendar", "US calendar", "calendar", "January/December"}:
        return "calendar"
    return convention


def _align(inputs):
    check(1 <= len(inputs) <= 10, "one to ten series required")
    first = inputs[0]
    for s in inputs[1:]:
        check(
            first.context.snapshot_id == s.context.snapshot_id
            and first.context.as_of == s.context.as_of,
            "different information sets",
        )
        check(
            first.definition.frequency == s.definition.frequency and _calendar(first) == _calendar(s),
            "incompatible frequencies or fiscal periods",
        )
        if s.definition.country_iso3 != first.definition.country_iso3:
            check(
                not any(
                    x.definition.source == "wdi"
                    or any("year_label_only" in r.quality_flags for r in x.rows)
                    for x in (first, s)
                ),
                "national reporting months unverified",
            )
    return [_index(s) for s in inputs]


def _window(window, minimum, low=2):
    integer(window, low, 366)
    integer(minimum, low, window)


def _stat(index, t, freq, window, minimum):
    start = shift(t, freq, 1 - window)
    vals = [index[k].value for i in range(window) if (k := shift(t, freq, -i)) in index]
    n = len(vals)
    if n < minimum or t not in index:
        return Statistic(t, start, n, None, None, None, None)
    value = index[t].value
    avg, sd = mean(vals), stdev(vals)
    mid = Decimal(100) * (2 * sum(v < value for v in vals) + vals.count(value)) / (2 * n)
    return Statistic(t, start, n, avg, sd, mid, (value - avg) / sd if sd else None)


def rolling(series, *, window, minimum):
    """Window includes the current slot. SD is a sample statistic in input units."""
    _window(window, minimum)
    index = _index(series)
    freq = series.definition.frequency
    return Features(
        (series.context,),
        "trailing mean, sample SD, midrank and z",
        window,
        minimum,
        tuple(_stat(index, r.period_start, freq, window, minimum) for r in series.rows),
    )


def rolling_correlation(x, y, *, window, minimum, lag=0):
    """Pearson x[t-lag] with y[t]. Trailing pairs only. Descriptive, non-causal."""
    _window(window, minimum, low=3)
    integer(lag, 0, 120)
    a, b = _align((x, y))
    freq = x.definition.frequency
    check(
        all(s.definition.measure_kind in RATES | {"percentage_point_change"} for s in (x, y)),
        "use rates, shares or registered changes for correlation",
    )
    pairs = {}
    for t, r in b.items():
        k = shift(t, freq, -lag)
        if k in a:
            if not lag:
                check(a[k].period_end == r.period_end, "period boundaries differ")
            pairs[t] = (float(a[k].value), float(r.value))
    result = []
    for r in y.rows:
        t = r.period_start
        values = [pairs[k] for i in range(window) if (k := shift(t, freq, -i)) in pairs]
        coefficient = None
        if t in pairs and len(values) >= minimum:
            try:
                coefficient = correlation(*zip(*values))
            except StatisticsError:  # Zero variance is not a zero correlation.
                pass
        result.append(Correlation(t, shift(t, freq, 1 - window), len(values), coefficient))
    return Features(
        (x.context, y.context),
        "Pearson x[t-lag] vs y[t], non-causal",
        window,
        minimum,
        tuple(result),
        lag,
    )


def base100(*inputs, start):
    """Compare relative paths. Never substitute a later base for an absent start."""
    indexes = _align(inputs)
    t0 = day(start)
    for s, idx in zip(inputs, indexes, strict=True):
        check(
            s.definition.measure_kind in LEVELS and s.definition.indicator != "leading_indicator",
            "requires a ratio-scale level or suitable index",
        )
        check(t0 in idx and idx[t0].value > 0, "missing or nonpositive common base")
        check(idx[t0].period_end == indexes[0][t0].period_end, "different base boundaries")
        check(all(r.value > 0 for k, r in idx.items() if k >= t0), "nonpositive path")
    dates = sorted({r.period_start for s in inputs for r in s.rows if r.period_start >= t0})
    rows = tuple(
        (t, tuple(100 * idx[t].value / idx[t0].value if t in idx else None for idx in indexes))
        for t in dates
    )
    return Rebased(tuple(s.context for s in inputs), t0, rows)


@dataclass(frozen=True, slots=True)
class Change:
    method: str
    value: Decimal
    unit: str
    prior_period: date
    parent_ids: tuple[str, str]


def _change(d, prior, last, method):
    if prior is None or prior.source_release_id != last.source_release_id:
        return None
    if d.measure_kind in RATES:
        value, unit = last.value - prior.value, "percentage points"
    elif (
        d.measure_kind in LEVELS
        and d.frequency in MONTHS
        and d.indicator not in {"leading_indicator", "life_expectancy_at_birth"}
    ):
        value, unit = ratio(last.value, prior.value), "%"
    else:
        value, unit = last.value - prior.value, d.canonical_unit
    if value is None:
        return None
    return Change(method, value, unit, prior.period_start, (prior.observation_id, last.observation_id))


@dataclass(frozen=True, slots=True)
class Volatility:
    change_sd: Decimal | None
    change_unit: str | None
    pairs: int


def _volatility(d, idx, t, window, minimum):
    changes = []
    for i in range(window):
        end = shift(t, d.frequency, -i)
        if end in idx:
            c = _change(d, idx.get(shift(end, d.frequency, -1)), idx[end], "one_period")
            if c:
                changes.append(c)
    sd = stdev(c.value for c in changes) if len(changes) >= minimum else None
    return Volatility(sd, changes[0].unit if changes else None, len(changes))


@dataclass(frozen=True, slots=True)
class Summary:
    context: Context
    previous: Reading | None
    changes: tuple[Change, ...]
    trend_periods: int
    trend_from: date | None
    direction: str | None
    statistic: Statistic | None
    volatility: Volatility | None
    window: int
    minimum: int
    missing: int
    partial: int


def summarize(series, *, window, minimum, trend_periods):
    """Describe the latest complete observation, never skip a missing lag to make a change."""
    _window(window, minimum)
    integer(trend_periods, 1, 120)
    idx = _index(series)
    d = series.definition
    freq = d.frequency
    last = series.context.latest_valid
    changes = []
    previous = direction = trend_from = stat = volatility = None
    if last is not None:
        t = last.period_start
        previous = idx.get(shift(t, freq, -1))
        if previous and previous.source_release_id != last.source_release_id:
            previous = None
        stat = _stat(idx, t, freq, window, minimum)
        volatility = _volatility(d, idx, t, window, minimum)
        trend_from = shift(t, freq, -trend_periods)
        if trend_from in idx and idx[trend_from].source_release_id == last.source_release_id:
            diff = last.value - idx[trend_from].value
            direction = "up" if diff > 0 else "down" if diff < 0 else "flat"
        steps = {"M": (("mom", 1), ("yoy", 12)), "Q": (("qoq", 1), ("yoy", 4)), "A": (("yoy", 1),)}.get(
            freq, (("one_period", 1),)
        )
        for method, lag in steps:
            change = _change(d, idx.get(shift(t, freq, -lag)), last, method)
            if change:
                changes.append(change)
    return Summary(
        series.context,
        previous,
        tuple(changes),
        trend_periods,
        trend_from,
        direction,
        stat,
        volatility,
        window,
        minimum,
        sum(r.value is None for r in series.rows),
        sum(r.is_partial for r in series.rows),
    )
