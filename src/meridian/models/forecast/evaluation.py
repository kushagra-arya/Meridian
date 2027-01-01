"""Development, embargo, calibration and untouched test blocks in information time."""

from datetime import date
from math import ceil, sqrt
from statistics import StatisticsError, correlation, fmean, pstdev

from meridian.ingest.contracts import check, shift_month

from .contracts import Band, Coverage, Disabled, Fold, Metric
from .estimators import ORDER, fit, methods, predict
from .panel import month_end, months


def metric(rows, method):
    check(rows and len({r.horizon for r in rows}) == 1 and len({r.origin for r in rows}) == len(rows))
    errors = [r.predictions[method] - r.actual for r in rows]
    naive = fmean(abs(r.predictions["persistence"] - r.actual) for r in rows)
    moves = [
        (r.predictions[method] - r.predictions["persistence"], r.actual - r.predictions["persistence"])
        for r in rows
    ]
    defined = [a * b > 0 for a, b in moves if abs(a) > 1e-10 and abs(b) > 1e-10]
    mae = fmean(map(abs, errors))
    return Metric(
        n=len(errors),
        mae=mae,
        rmse=sqrt(fmean(e**2 for e in errors)),
        bias=fmean(errors),
        skill=1 - mae / naive if naive else None,
        direction_n=len(defined),
        direction=fmean(defined) if defined else None,
    )


def select(validation, cfg):
    check(all(r.split == "validation" for r in validation) and len(validation) >= cfg["min_validation"])
    scores = {m: metric(validation, m) for m in ORDER if m in validation[0].predictions}
    ceiling = min(s.mae for s in scores.values()) * (1 + cfg["simplicity_tolerance"])
    return next(m for m, s in scores.items() if s.mae <= ceiling), scores


def calibrate(rows, champion, minimum):
    check(rows and all(r.split == "calibration" and r.horizon == rows[0].horizon for r in rows))
    # JSON object keys are strings, whereas YAML probability keys are integers.
    minimum = {int(level): count for level, count in minimum.items()}
    check(set(minimum) == {80, 95} and 0 < minimum[80] <= minimum[95])
    errors = sorted(abs(r.predictions[champion] - r.actual) for r in rows)
    n = len(errors)
    result = []
    for level in (80, 95):
        k = ceil((n + 1) * level / 100)
        radius = errors[k - 1] if n >= minimum[level] and k <= n else None
        warning = (
            f"Only {n} calibration errors. Require {minimum[level]}."
            if radius is None
            else "Dependent historical errors. Coverage can shift across periods."
        )
        result.append(Band(level=level, n=n, rank=k, radius=radius, warning=warning))
    return tuple(result)


def coverage(rows, champion, b, *, rate):
    check(rows and all(r.split == "test" for r in rows))
    if b.radius is None:
        return Coverage(issued=0, coverage=None, mean_width=None)
    ranges = [b.bounds(r.predictions[champion], rate=rate) for r in rows]
    return Coverage(
        issued=len(rows),
        coverage=fmean(lo <= r.actual <= hi for r, (lo, hi) in zip(rows, ranges, strict=True)),
        mean_width=fmean(hi - lo for lo, hi in ranges),
    )


def diagnostic(w):
    series = dict(w.series)

    def acf(lag):
        pairs = [
            (y, series[shift_month(t, -lag)]) for t, y in w.series if shift_month(t, -lag) in series
        ]
        try:
            return correlation(*zip(*pairs))
        except StatisticsError:
            return None

    vals = list(series.values())
    return {
        "lag1": acf(1),
        "lag12": acf(12),
        "half_mean_shift_pp": fmean(vals[len(vals) // 2 :]) - fmean(vals[: len(vals) // 2]),
        "sd": pstdev(vals),
    }


def split_dates(cfg, reg):
    spec = cfg["splits"][reg.country]
    a, b = map(date.fromisoformat, spec["validation"])
    c, d = map(date.fromisoformat, spec["calibration"])
    e = date.fromisoformat(spec["test_start"])
    check(
        a < b and shift_month(b, 6) < c < d and shift_month(d, 6) < e,
        "labels have not matured between blocks",
    )
    return {"validation": (a, b), "calibration": (c, d), "test": (e, reg.end)}


def evaluate(history, cfg):
    reg = history.registry
    settings = cfg["selection"]
    spans = split_dates(cfg, reg)
    first = history.window(spans["validation"][0], settings["inner_min"])
    ladder = methods(first, settings)

    def block(split):
        rows = []
        minimum = reg.train_min if split == "test" else settings["inner_min"]
        for origin in months(*spans[split]):
            target = shift_month(origin, history.h)
            if target not in history.y:
                continue
            try:
                w = history.window(origin, minimum)
            except Disabled:
                continue
            predictions = {m: predict(fit(w, m, settings, cfg["seed"]), w) for m in ladder}
            rows.append(
                Fold(
                    split=split,
                    origin=month_end(origin),
                    last_known=w.series[-1][0],
                    target=w.target,
                    horizon=history.h,
                    known_n=len(w.series),
                    training_pairs=len(w.pairs),
                    last_training_label=w.pairs[-1].target,
                    actual=history.y[w.target],
                    predictions=predictions,
                )
            )
        return rows

    validation = block("validation")
    champion, scores = select(validation, settings)
    calibration = block("calibration")
    bands = calibrate(calibration, champion, settings["min_calibration"])
    test = block("test")
    check(len(test) >= reg.holdout_min, "not enough outer test observations")
    check(
        validation[-1].target <= calibration[0].last_known
        and calibration[-1].target <= test[0].last_known
    )
    results = {m: metric(test, m) for m in ladder}
    subperiods = {}
    for year in sorted({r.target.year for r in test}):
        subset = [r for r in test if r.target.year == year]
        subperiods[str(year)] = {m: metric(subset, m) for m in (champion, "persistence")}
    return {
        "terms": first.terms,
        "selection": scores,
        "champion": champion,
        "calibration": bands,
        "diagnostics": diagnostic(first),
        "results": results,
        "coverage": tuple(coverage(test, champion, b, rate=not history.index) for b in bands),
        "subperiods": subperiods,
        "rows": tuple(validation + calibration + test),
    }
