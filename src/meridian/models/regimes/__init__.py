"""Descriptive quarterly GDP and CPI states. No target prediction or event tagging."""

import os
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta

import numpy as np
from pydantic import model_validator
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from sklearn.metrics import adjusted_rand_score
from threadpoolctl import threadpool_limits

from meridian.ingest.contracts import check, shift_month
from meridian.models.evidence import Evidence, Provenance, Record

from .mixture import Diagnostic, fit, rejected_diagnostics, screen


@contextmanager
def single_thread():
    # Avoid the optional WMIC core query on Windows, where the tool may be absent.
    previous = os.environ.get("LOKY_MAX_CPU_COUNT")
    try:
        os.environ["LOKY_MAX_CPU_COUNT"] = "1"
        with threadpool_limits(limits=1):
            yield
    finally:
        if previous is None:
            os.environ.pop("LOKY_MAX_CPU_COUNT", None)
        else:
            os.environ["LOKY_MAX_CPU_COUNT"] = previous


def quadrant(growth, inflation, threshold):
    check(threshold >= 0)
    if growth is None or inflation is None:
        return None
    if abs(growth) <= threshold or abs(inflation) <= threshold:
        return "near_threshold"
    return ("inflationary" if inflation > 0 else "disinflationary") + (
        "_expansion" if growth > 0 else "_slowdown"
    )


def momentum(values, t, window):
    # Difference between consecutive trailing averages, requiring the entire union.
    points = [values.get(shift_month(t, -3 * j)) for j in range(window + 1)]
    if None in points:
        return None
    return (points[0] - points[-1]) / window


class State(Record):
    start: date
    end: date
    pseudo_day: date
    gdp: float | None
    cpi: float | None
    growth_change: float | None
    inflation_change: float | None
    missing: tuple[str, ...]
    parent_ids: tuple[str, ...]
    known_from: str | None
    rule: str | None
    phase: str
    cluster: int | None = None
    probabilities: tuple[float, ...] | None = None
    expanding_cluster: int | None = None

    @model_validator(mode="after")
    def valid(self):
        check(bool(self.missing) == (self.rule is None))
        if self.probabilities is not None:
            check(
                self.cluster == int(np.argmax(self.probabilities))
                and all(0 <= x <= 1 for x in self.probabilities)
                and abs(sum(self.probabilities) - 1) < 1e-7
            )
        else:
            check(self.cluster is None)
        return self


class Interval(Record):
    path: str
    state: str
    start: date
    end: date
    periods: int


class Transition(Record):
    path: str
    previous: str
    following: str
    count: int
    probability: float


class Center(Record):
    component: int
    growth_pp: float
    inflation_pp: float
    label: str | None
    training_n: int
    forward_n: int


class Result(Record):
    provenance: Provenance
    mode: str = "latest_revised_descriptive"
    training_start: date
    training_end: date
    forward_start: date
    history: tuple[State, ...]
    current: State
    intervals: tuple[Interval, ...]
    transitions: tuple[Transition, ...]
    candidates: tuple[Diagnostic, ...]
    centers: tuple[Center, ...]
    counts: dict[str, dict[str, int]]
    stability: dict
    scaler: dict
    settings: dict
    warnings: tuple[str, ...]


def path_summary(history, field):
    counts = Counter()
    transitions = Counter()
    intervals = []
    prev = None
    last = None
    for row in history:
        val = getattr(row, field)
        state = None if val is None else str(val)
        consecutive = last is not None and shift_month(last, 3) == row.start
        if state is not None:
            counts[state] += 1
            if consecutive and prev is not None:
                transitions[prev, state] += 1
            if consecutive and prev == state:
                b = intervals.pop()
                intervals.append(
                    Interval(path=field, state=state, start=b.start, end=row.end, periods=b.periods + 1)
                )
            else:
                intervals.append(
                    Interval(path=field, state=state, start=row.start, end=row.end, periods=1)
                )
        prev, last = state, row.start
    totals = Counter()
    for (a, b), n in transitions.items():
        totals[a] += n
    matrix = [
        Transition(path=field, previous=a, following=b, count=n, probability=n / totals[a])
        for (a, b), n in sorted(transitions.items())
    ]
    return dict(counts), intervals, matrix


def align(gdp, cpi, window, threshold):
    g = {p.period: p for p in gdp}
    c = {shift_month(p.period, -2): p for p in cpi if p.period.month % 3 == 0}
    values = [{t: p.value for t, p in src.items()} for src in (g, c)]
    rows = []
    t = min(g)
    while t <= max(g):
        inputs = []
        missing = []
        for name, src in (("GDP", g), ("CPI", c)):
            for i in range(window + 1):
                period = shift_month(t, -3 * i)
                if period in src:
                    inputs.append(src[period])
                else:
                    missing.append(f"{name} for quarter {period}")
        a, b = (momentum(v, t, window) for v in values)
        rows.append(
            State(
                start=t,
                end=shift_month(t, 3) - timedelta(days=1),
                pseudo_day=shift_month(t, 4) - timedelta(days=1),
                gdp=values[0].get(t),
                cpi=values[1].get(t),
                growth_change=a,
                inflation_change=b,
                rule=quadrant(a, b, threshold),
                missing=missing,
                phase="missing" if missing else "unassigned",
                parent_ids=[p.observation_id for p in inputs],
                known_from=None if missing else max(p.available_at for p in inputs),
            )
        )
        t = shift_month(t, 3)
    return rows


def centroid_labels(centers, threshold):
    names = [quadrant(a, b, threshold) for a, b in centers]
    return [name if name != "near_threshold" and names.count(name) == 1 else None for name in names]


def analyze(evidence=None, country="USA"):
    e = evidence or Evidence()
    gate = e.gates.get((country, "regimes"), {})
    check(
        country == "USA" and gate.get("status") == "READY_PSEUDO_REALTIME",
        "Regimes disabled. Requires 80 training quarters plus 16 holdouts.",
    )
    g, c = e.load("usa_gdp"), e.load("usa_cpi")
    cfg = e.cfg["regimes"]
    policy = e.policy["regimes"]
    n = policy["train"]
    rows = align(g.points, c.points, cfg["window"], cfg["threshold_pp"])
    valid = [i for i, r in enumerate(rows) if r.rule is not None]
    check(len(valid) >= n + policy["holdout"], "too few complete feature pairs")
    check(valid == list(range(valid[0], len(rows))), "regime study requires contiguous paired features")
    x = np.asarray([(rows[i].growth_change, rows[i].inflation_change) for i in valid])
    rules = [rows[i].rule for i in valid]
    stability = {}
    warnings = [
        "Latest revisions. Historical forward checks use a one-month embargo, not verified vintages.",
        "Membership probabilities describe fitted components. No official recession classification.",
    ]
    for window in cfg["windows"]:
        other = align(g.points, c.points, window, cfg["threshold_pp"])
        pairs = [(rows[i].rule, other[i].rule) for i in valid[n:] if other[i].rule is not None]
        stability[f"window_{window}"] = sum(a == b for a, b in pairs) / len(pairs)
    centers = []
    scaler = {}
    stability["unchanged_share"] = float(
        np.mean([rules[j] == rules[j - 1] for j in range(n, len(rules))])
    )
    with single_thread():
        model, diagnostics = screen(x[:n], cfg)
        if not model:
            warnings.append("No supported multistate mixture. Use quadrants alone.")
            stability.update(rejected_diagnostics(x, n, cfg, diagnostics))
        else:
            k = model.model.n_components
            probs = model.probabilities(x)
            labels = probs.argmax(axis=1)
            mapped = centroid_labels(model.centers, cfg["threshold_pp"])
            scaler = {
                "mean": model.scaler.mean_.tolist(),
                "scale": model.scaler.scale_.tolist(),
                "lower": model.lower.tolist(),
                "upper": model.upper.tolist(),
            }
            centers = [
                Center(
                    component=j,
                    growth_pp=a,
                    inflation_pp=b,
                    label=mapped[j],
                    training_n=int(sum(labels[:n] == j)),
                    forward_n=int(sum(labels[n:] == j)),
                )
                for j, (a, b) in enumerate(model.centers)
            ]
            aris = []
            agreements = []
            for j, i in enumerate(valid):
                expanding = None
                if j >= n:
                    refit, _, _ = fit(x[:j], k, cfg, cfg["seeds"][0])
                    if refit.model.converged_:
                        a, b = linear_sum_assignment(cdist(refit.centers, model.centers))
                        expanding = int(
                            dict(zip(a, b, strict=True))[refit.probabilities(x[j : j + 1]).argmax()]
                        )
                        agreements.append(expanding == labels[j])
                        aris.append(
                            adjusted_rand_score(labels[:j], refit.probabilities(x[:j]).argmax(axis=1))
                        )
                rows[i] = State.model_validate(
                    {
                        **rows[i].model_dump(),
                        "cluster": int(labels[j]),
                        "probabilities": tuple(probs[j]),
                        "expanding_cluster": expanding,
                    }
                )
            matched = [mapped[labels[j]] == rules[j] for j in range(n, len(x)) if mapped[labels[j]]]
            stability.update(
                refits=len(aris),
                median_ari=float(np.median(aris)) if aris else None,
                expanding_agreement=float(np.mean(agreements)) if agreements else None,
                mapped_n=len(matched),
                rule_agreement=float(np.mean(matched)) if matched else None,
            )
            if min(z.forward_n for z in centers) < 2:
                warnings.append("At least one component has fewer than two forward assignments.")
    for j, i in enumerate(valid):
        rows[i] = rows[i].model_copy(update={"phase": "training" if j < n else "forward_pseudo"})
    counts = {}
    intervals = []
    trans = []
    for path in ("rule", "cluster"):
        counts[path], runs, edges = path_summary(rows, path)
        intervals.extend(runs)
        trans.extend(edges)
    return Result(
        provenance=e.provenance(g.source, c.source),
        training_start=rows[valid[0]].start,
        training_end=rows[valid[n - 1]].start,
        forward_start=rows[valid[n]].start,
        history=rows,
        current=rows[-1],
        counts=counts,
        intervals=intervals,
        transitions=trans,
        candidates=diagnostics,
        centers=centers,
        stability=stability,
        scaler=scaler,
        settings=cfg,
        warnings=warnings,
    )
