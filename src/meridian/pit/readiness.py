"""Calendar-exact counts only. No fitting, forecast generation or performance selection."""

from bisect import bisect_left
from collections import defaultdict
from datetime import timedelta
from itertools import groupby

from meridian.ingest.contracts import shift_month
from meridian.warehouse.derive import ratio

VERIFIED = "READY_VERIFIED"
PSEUDO = "READY_PSEUDO_REALTIME"
CONDITIONAL = "CONDITIONAL"
BLOCKED = "BLOCKED"

SPECS = {
    "gdp_nowcast": ("Q", "real_gdp", "YoY"),
    "cpi_forecast": ("M", "cpi_headline", "YoY"),
    "industrial_production": ("M", "industrial_production", "YoY"),
    "unemployment": ("M", "unemployment", "level"),
    "regimes": ("Q", "real_gdp", "YoY plus quarter-end CPI YoY"),
    "break_gdp": ("Q", "real_gdp", "YoY"),
    "break_cpi": ("M", "cpi_headline", "YoY"),
    "cpi_contributions": ("M", "cpi_headline", "exact annual contributions"),
    "scenarios": ("Q", "real_gdp", "YoY with prior-quarter exposures"),
}


def month_end(d):
    return shift_month(d, 1) - timedelta(days=1)


def months(a, b):
    return (b.year - a.year) * 12 + b.month - a.month


def runs(periods, step):
    result = []
    for _, group in groupby(
        enumerate(sorted(set(periods))),
        key=lambda pair: pair[1].year * 12 + pair[1].month - step * pair[0],
    ):
        values = [x[1] for x in group]
        result.append({"start": values[0], "end": values[-1], "periods": len(values)})
    return result


def coverage(grid, usable, step):
    span = months(min(grid), max(grid)) // step + 1 if grid else 0
    segments = runs(usable, step)
    return {
        "start": min(usable, default=None),
        "end": max(usable, default=None),
        "usable_periods": len(usable),
        "span_slots": span,
        "missing_slots": span - len(usable),
        "segments": segments,
        "longest_segment": max((s["periods"] for s in segments), default=0),
    }


def exact_yoy(points):
    # Same source, same definition, same release identity. Do not mix a revised numerator
    # and an old denominator merely because both have appeared by the requested date.
    by_date = {p.period_start: p for p in points}
    result = {}
    for d, p in by_date.items():
        base = by_date.get(shift_month(d, -12))
        if (
            base
            and p.definition_id == base.definition_id
            and p.source_release_id == base.source_release_id
            and p.frequency in ("Q", "M")
            and p.series_id == base.series_id
            and p.lane == base.lane == "observed"
        ):
            y = ratio(p.value, base.value)
            if y is not None:
                result[d] = y
    return result


def recent(d, known, step, n):
    return all(shift_month(d, -step * j) in known for j in range(n))


def eligibility(target, signals, method, h, policy):
    """Rolling latest-revised eligibility. h is lead in months or quarter month for a nowcast."""
    train = policy["train"]
    lag = policy["recent"]
    dates = sorted(target)
    origins = []
    for i, d in enumerate(dates):
        if method in ("cpi_forecast", "industrial_production", "unemployment"):
            origin = shift_month(d, -h)
            last = shift_month(origin, -1)
            # h-month lead plus one assumed reporting month. Ensure past outcomes
            # and lags exist, including a seasonal comparator for the scored month.
            available = bisect_left(dates, origin)
            if available < train or not recent(last, target, 1, lag) or shift_month(d, -12) not in target:
                continue
        elif method == "gdp_nowcast":
            origin = shift_month(d, h - 1)
            if i < train or not recent(shift_month(d, -3), target, 3, lag):
                continue
            if shift_month(origin, -1) not in signals:
                continue
        elif method == "scenarios":
            # One quarter ahead of the last known target at the first month close.
            origin = d
            if i < train or not recent(shift_month(d, -3), target, 3, lag):
                continue
        else:
            step = 1 if method == "break_cpi" else 3
            if i < train or not recent(d, target, step, lag):
                continue
            origin = shift_month(d, step)  # quarter/month closed plus a full reporting month
        origins.append((month_end(origin), d))
    return origins


def selection(history, iso, method):
    _, indicator, mode = SPECS[method]
    if iso == "IND" and indicator == "industrial_production":
        indicator = "iip_overall"
    prefix = {"USA": "fred", "IND": "mospi-release"}.get(iso)
    sid = f"{prefix}.{iso}.{indicator}" if prefix else None
    if sid not in history.by_series:
        return None, [], {}, set(), 0
    rows = history.latest(sid, missing=True)
    points = [p for p in rows if p.value is not None]
    if mode == "level":
        target = {p.period_start: p.value for p in points}
    else:
        target = exact_yoy(rows)
    raw_count = len(target)
    if method == "regimes":
        cpi = exact_yoy(history.latest(f"{prefix}.{iso}.cpi_headline"))
        target = {d: v for d, v in target.items() if shift_month(d, 2) in cpi}
    if method == "scenarios":
        jobs = exact_yoy(
            history.latest(
                "fred.USA.nonfarm_payrolls" if iso == "USA" else "mospi-release.IND.iip_overall"
            )
        )
        rates = {
            p.period_start.replace(day=1)
            for p in history.latest(
                "fred.USA.effective_funds" if iso == "USA" else "rbi.IND.scb_credit_growth"
            )
        }
        target = {
            d: v for d, v in target.items() if shift_month(d, -1) in jobs and shift_month(d, -1) in rates
        }
    if method == "cpi_contributions":
        # No approved exhaustive hierarchy in this snapshot. Never infer weights.
        target = {}
    grid = {p.period_start for p in rows}
    if mode != "level" and grid:
        earliest = shift_month(min(grid), 12)
        grid = {d for d in grid if d >= earliest}
    return sid, rows, target, grid, raw_count


def strict_sets(history):
    """Evaluate actual snapshot inputs only on the six recorded panel capture dates."""
    gdp = "alfred.USA.real_gdp"
    payroll = "alfred.USA.nonfarm_payrolls"
    dates = sorted({p.knowledge() for p in history.rows(payroll) if p.knowledge()})
    proof = []
    for cutoff in dates:
        current = history.as_of(cutoff, gdp)
        realised = exact_yoy(current)
        jobs = exact_yoy(history.as_of(cutoff, payroll))
        month = (cutoff.month - 1) % 3 + 1
        quarter = shift_month(cutoff, 1 - month)
        last_job = shift_month(cutoff, -1)
        target = next((x for x in history.initial_release(gdp) if x.period_start == quarter), None)
        truth = exact_yoy(history.as_of(target.knowledge(), gdp)) if target else {}
        proof.append(
            {
                "cutoff": cutoff,
                "quarter": quarter,
                "month": month,
                "prior_yoy_quarters": len(realised),
                "payroll_latest": max(jobs, default=None),
                "signal_in_hand": last_job in jobs,
                "advance_level_available_later": bool(target),
                "advance_yoy_scorable": quarter in truth,
                "complete_origin": bool(
                    quarter in truth
                    and len(realised) >= history.policy["methods"]["gdp_nowcast"]["train"]
                    and last_job in jobs
                ),
            }
        )
    return proof


def strict_monthly(history, indicator, h, method, policy):
    sid = f"alfred.USA.{indicator}"
    panels = {x.knowledge() for x in history.rows("alfred.USA.nonfarm_payrolls")}
    cutoffs = sorted(
        {p.knowledge() for p in history.rows(sid) if p.knowledge() and p.knowledge() in panels}
    )
    result = []
    for d in cutoffs:
        rows = history.as_of(d, sid)
        values = exact_yoy(rows) if method != "unemployment" else {p.period_start: p.value for p in rows}
        target = shift_month(d, h)
        first = next((x for x in history.initial_release(sid) if x.period_start == target), None)
        if (
            not first
            or len(values) < policy["train"]
            or not recent(shift_month(d, -1), values, 1, policy["recent"])
        ):
            continue
        if method != "unemployment" and target not in exact_yoy(history.as_of(first.knowledge(), sid)):
            continue
        result.append(d)
    return result


def audit_methods(history, countries):
    snapshots = strict_sets(history)
    signals = exact_yoy(history.latest("fred.USA.nonfarm_payrolls"))
    matrix = []
    origin_rows = []
    for iso in countries:
        for method, (freq, indicator, mode) in SPECS.items():
            policy = history.policy["methods"][method]
            sid, rows, base, grid, valid = selection(history, iso, method)
            us = iso == "USA"
            vintage_sid = f"alfred.USA.{indicator}"
            vintages = history.rows(vintage_sid) if us else []
            dates = {p.source_release_id for p in vintages if p.source_release_id}
            native = [p for p in rows if p.value is not None]
            # Differentiate internal holes, unavailable denominators and missing required signals.
            native_span = coverage(
                {p.period_start for p in rows}, {p.period_start for p in native}, 3 if freq == "Q" else 1
            )
            for h in policy["horizons"]:
                target = base
                if method == "gdp_nowcast":
                    signal_dates = (
                        signals if us else exact_yoy(history.latest("mospi-release.IND.iip_overall"))
                    )
                    target = {d: v for d, v in base.items() if shift_month(d, h - 2) in signal_dates}
                summary = coverage(grid, target, 3 if freq == "Q" else 1)
                candidates = eligibility(target, signals if us else {}, method, h, policy) if us else []
                verified = []
                if us and method == "gdp_nowcast":
                    verified = [
                        x["cutoff"] for x in snapshots if x["month"] == h and x["complete_origin"]
                    ]
                if us and freq == "M" and h:
                    verified = strict_monthly(history, indicator, h, method, policy)
                status = BLOCKED
                reason = "No approved high-frequency national target in this archive. Annual data are ineligible."
                if sid:
                    reason = "Insufficient same-definition targets, usable lags or validation dates."
                    if method == "cpi_contributions":
                        reason = "Incomplete component hierarchy or dated official relative weights. No exact contributions."
                    elif method == "scenarios" and not us:
                        reason = "No aligned long quarterly target and lagged national exposure panel."
                    elif method == "scenarios" and len(candidates) >= policy["holdout"]:
                        status = CONDITIONAL
                        reason = "Aligned descriptive sample only. Specify defensible shocks and check lag, overlap and collinearity."
                    elif len(verified) >= policy["holdout"] > 0:
                        status = VERIFIED
                        reason = "Meets vintage, signal, history and holdout requirements."
                    elif (
                        len(candidates) >= policy["holdout"] > 0
                        and summary["longest_segment"] >= policy["train"]
                    ):
                        status = PSEUDO
                        reason = "Latest revisions under a one-month embargo only. No adequate historical vintage panel."
                basis = "no target"
                if sid:
                    basis = "local first seen" if us else "sparse dated releases"
                    if dates:
                        basis += "; separate short ALFRED panel"
                hlabel = (
                    f"M{h}"
                    if method == "gdp_nowcast"
                    else f"{h}M"
                    if h and freq == "M"
                    else "1Q"
                    if h
                    else "retrospective"
                )
                latest = max((x[0] for x in candidates), default=None)
                row = dict(
                    country=iso,
                    method=method,
                    series_id=sid,
                    frequency=freq,
                    target=mode,
                    horizon=hlabel,
                    status=status,
                    reason=reason,
                    native_rows=len(rows),
                    native_non_null=len(native),
                    native_missing=native_span["missing_slots"],
                    native_start=native_span["start"],
                    native_end=native_span["end"],
                    transform_valid_periods=valid,
                    **summary,
                    train_min=policy["train"],
                    holdout_min=policy["holdout"],
                    verified_origins=len(verified),
                    pseudo_origins=len(candidates),
                    last_verified=max(verified, default=None),
                    last_pseudo=latest,
                    last_scored_period=candidates[-1][1] if candidates else None,
                    vintage_cutoffs=len(dates),
                    first_prints=len(history.initial_release(vintage_sid)) if us else 0,
                    release_status=basis,
                    revision_support="sampled" if dates else "no verified panel",
                    feasible_horizon=hlabel if status in (VERIFIED, PSEUDO) else None,
                )
                matrix.append(row)
                for origin, d in candidates:
                    origin_rows.append(
                        {
                            "country": iso,
                            "method": method,
                            "horizon": hlabel,
                            "origin": origin,
                            "target_period_start": d,
                            "mode": "latest_revised_diagnostic"
                            if method == "scenarios"
                            else "pseudo_realtime",
                        }
                    )
    return matrix, origin_rows, snapshots


def comparisons(history, countries):
    rows = []
    by_country = {}
    for iso in countries:
        indicators = {
            s: history.latest(s, missing=True) + history.latest(s, lane="estimates", missing=True)
            for s in history.by_series
            if s.startswith(f"wdi.{iso}.")
        }
        years = defaultdict(set)
        values = defaultdict(set)
        for sid, points in indicators.items():
            for p in points:
                years[p.period_start].add(sid)
                if p.value is not None:
                    values[p.period_start].add(sid)
        complete = {d for d, keys in values.items() if len(keys) == 8}
        by_country[iso] = complete
        rows.append(
            dict(
                country=iso,
                method="international_comparison",
                series_id=f"wdi.{iso}.*",
                target="Eight reported annual labels",
                frequency="A",
                horizon="cross-section",
                status=VERIFIED if complete else BLOCKED,
                reason="Descriptive WDI labels only, including provider estimates. Fiscal alignment unresolved.",
                native_rows=sum(map(len, indicators.values())),
                native_non_null=sum(map(len, values.values())),
                native_missing=sum(len(k) for k in years.values()) - sum(map(len, values.values())),
                native_start=min(years, default=None),
                native_end=max(years, default=None),
                transform_valid_periods=len(complete),
                **coverage(years, complete, 12),
                train_min=None,
                holdout_min=None,
                verified_origins=0,
                pseudo_origins=0,
                last_verified=None,
                last_pseudo=None,
                last_scored_period=None,
                vintage_cutoffs=0,
                first_prints=0,
                release_status="local first seen",
                revision_support="one snapshot",
                feasible_horizon="reported year labels" if complete else None,
            )
        )
        sid = f"imf.{iso}.real_gdp_growth"
        outlook = history.latest(sid, lane="projections")
        confirmed = {p.period_start for p in outlook if p.status == "projected"}
        releases = {p.source_release_id for p in outlook if p.source_release_id and p.source_published_at}
        ready = bool(confirmed and releases)
        grid = {p.period_start for p in outlook if p.status == "projected"}
        rows.append(
            dict(
                country=iso,
                method="official_weo_outlook",
                series_id=sid,
                target="Official annual GDP growth projection, display only",
                frequency="A",
                horizon="edition",
                status=VERIFIED if ready else BLOCKED,
                reason="Only explicit projection labels. One edition cannot measure historical forecast accuracy.",
                native_rows=len(outlook),
                native_non_null=len(outlook),
                native_missing=0,
                native_start=min((p.period_start for p in outlook), default=None),
                native_end=max((p.period_start for p in outlook), default=None),
                transform_valid_periods=len(confirmed),
                **coverage(grid, confirmed, 12),
                train_min=None,
                holdout_min=None,
                verified_origins=0,
                pseudo_origins=0,
                last_verified=None,
                last_pseudo=None,
                last_scored_period=None,
                vintage_cutoffs=len(releases),
                first_prints=0,
                release_status=" | ".join(sorted(releases)),
                revision_support="single edition",
                feasible_horizon=",".join(str(x.year) for x in sorted(confirmed)) or None,
            )
        )
    return rows, sorted(set.intersection(*by_country.values()))
