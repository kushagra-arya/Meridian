"""Stage-specific forecast errors and strictly prequential calibration."""

from math import ceil, sqrt
from statistics import fmean

from meridian.ingest.contracts import check

from .contracts import Band, Score


def score(rows, method):
    if not rows:
        return None
    check(len({r.stage for r in rows}) == 1 and len({r.actual.quarter for r in rows}) == len(rows))
    pairs = [(r.estimates[method], r.actual.value) for r in rows]
    errors = [p - y for p, y in pairs]
    mae = fmean(map(abs, errors))
    signs = [p * y > 0 for p, y in pairs if p != 0 and y != 0]

    def skill(name):
        baseline = fmean(abs(r.estimates[name] - r.actual.value) for r in rows)
        return 1 - mae / baseline if baseline else None

    return Score(
        n=len(rows),
        mae=mae,
        rmse=sqrt(fmean(e**2 for e in errors)),
        bias=fmean(errors),
        direction_n=len(signs),
        direction_accuracy=fmean(signs) if signs else None,
        mae_skill_persistence=skill("persistence"),
        mae_skill_average=skill("average"),
    )


def prior_errors(rows, stage, quarter, cutoff):
    eligible = sorted(
        (
            r
            for r in rows
            if r.stage == stage and r.actual.quarter < quarter and r.actual.publication <= cutoff
        ),
        key=lambda r: r.actual.quarter,
    )
    check(len({r.actual.quarter for r in eligible}) == len(eligible), "duplicate calibration quarter")
    return eligible


def bands(point, prior, minimum):
    """Order statistic of absolute primary errors. Stage and release filters applied upstream."""
    errors = sorted(abs(r.estimates["ridge"] - r.actual.value) for r in prior)
    n = len(errors)
    result = []
    for nominal in (80, 95):
        rank = ceil((n + 1) * nominal / 100)
        if n < minimum[nominal] or rank > n:
            b = Band(
                nominal=nominal,
                calibration_n=n,
                lower=None,
                upper=None,
                diagnostic=f"Abstain. Need at least {minimum[nominal]} released errors at this stage.",
            )
        else:
            radius = errors[rank - 1]
            b = Band(
                nominal=nominal,
                calibration_n=n,
                lower=point - radius,
                upper=point + radius,
                diagnostic=f"Exploratory rank {rank}/{n}. Small dependent sample, coverage uncertain.",
            )
        result.append(b)
    return tuple(result)


def diagnostic(rows, index):
    items = [(r.intervals[index], r.actual.value) for r in rows if r.intervals[index].lower is not None]
    if not items:
        return (0, None, None)
    return (
        len(items),
        fmean(b.lower <= y <= b.upper for b, y in items),
        fmean(b.upper - b.lower for b, _ in items),
    )
