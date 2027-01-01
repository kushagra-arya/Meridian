"""Offline segmentation of uninterrupted, compatible YoY histories."""

from datetime import date
from typing import Literal

import numpy as np
import ruptures as rpt
from statsmodels.tsa.stattools import acf

from meridian.ingest.contracts import check, shift_month
from meridian.models.evidence import Evidence, Provenance, Record


class Summary(Record):
    first: date
    last: date
    n: int
    mean_yoy: float
    sd_yoy: float | None
    mean_absolute_step: float | None
    step_sd: float | None


class Candidate(Record):
    period: date
    channel: Literal["mean", "variability"]
    before: Summary
    after: Summary
    penalty: float
    multiplier: float
    primary: bool
    supported_at: tuple[float, ...]
    clipped_match: bool
    sensitivity: str
    statistic_change: float
    interpretation: str


class Rolling(Record):
    split: date
    window_end: date
    delta_mean_pp: float
    delta_sd_pp: float


class Segment(Record):
    span: Summary
    used: bool
    reason: str | None
    penalty_grid: dict[str, list[float]]
    autocorrelation: dict[str, float | None]
    candidates: tuple[Candidate, ...]
    rolling: tuple[Rolling, ...]


class MethodChange(Record):
    period: date
    mixed_through: date
    basis: str
    documentation: str


class Study(Record):
    provenance: Provenance
    target: str
    mode: Literal["retrospective"] = "retrospective"
    detector: str = "PELT L2, unit population variance"
    min_segment: int
    minimum_span: int
    settings: dict
    methodology: MethodChange | None
    excluded_mixed: tuple[date, ...]
    segments: tuple[Segment, ...]
    warnings: tuple[str, ...]


def summarize(rows):
    y = np.array([r.value for r in rows])
    diff = np.diff(y)
    return Summary(
        first=rows[0].period,
        last=rows[-1].period,
        n=len(y),
        mean_yoy=float(y.mean()),
        sd_yoy=float(y.std(ddof=1)) if len(y) > 1 else None,
        mean_absolute_step=float(np.abs(diff).mean()) if len(diff) else None,
        step_sd=float(diff.std(ddof=1)) if len(diff) > 1 else None,
    )


def partition(rows, step, change=None):
    """No adjacent comparison across holes or a numerator/denominator basket mismatch."""
    spans = []
    excluded = []
    for r in rows:
        if change and change <= r.period < shift_month(change, 12):
            excluded.append(r.period)
            continue
        if not spans or shift_month(spans[-1][-1].period, step) != r.period:
            spans.append([])
        spans[-1].append(r)
    return spans, excluded


def cuts(values, minimum, penalty, clip=0.0):
    """Return zero-based first offsets of new segments, never the final sentinel."""
    check(minimum >= 2 and penalty > 0 and 0 <= clip < 0.5)
    y = np.asarray(values, dtype=float)
    check(y.ndim == 1 and np.isfinite(y).all(), "unusable input")
    if len(y) < 2 * minimum:
        return []
    if clip:
        y = np.clip(y, *np.quantile(y, [clip, 1 - clip]))
    if y.std() < 1e-10:
        return []
    z = (y - y.mean()) / y.std()
    offsets = rpt.Pelt(model="l2", min_size=minimum, jump=1).fit(z).predict(pen=penalty)
    check(offsets[-1] == len(y) and min(np.diff([0, *offsets])) >= minimum)
    return offsets[:-1]


def rolling(rows, minimum):
    y = np.asarray([r.value for r in rows])
    result = []
    for i in range(minimum, len(rows) - minimum + 1):
        left = y[i - minimum : i]
        right = y[i : i + minimum]
        result.append(
            Rolling(
                split=rows[i].period,
                window_end=rows[i + minimum - 1].period,
                delta_mean_pp=right.mean() - left.mean(),
                delta_sd_pp=right.std(ddof=1) - left.std(ddof=1),
            )
        )
    return result


def segment(rows, minimum, required, cfg, freq):
    span = summarize(rows)
    if len(rows) < max(required, 2 * minimum):
        return Segment(
            span=span,
            used=False,
            reason="insufficient contiguous same-method history",
            penalty_grid={},
            autocorrelation={},
            candidates=(),
            rolling=(),
        )
    y = np.asarray([r.value for r in rows])
    found = []
    lags = {}
    penalties = {}
    tolerance = cfg["tolerance"][freq]
    for channel, signal, offset in (("mean", y, 0), ("variability", np.abs(np.diff(y)), 1)):
        lags[channel] = float(acf(signal, nlags=1, fft=False)[1]) if signal.std() > 1e-10 else None
        grid = {v: float(v * np.log(len(signal))) for v in cfg["multipliers"]}
        penalties[channel] = list(grid.values())
        paths = {v: cuts(signal, minimum, p) for v, p in grid.items()}
        for v, boundaries in paths.items():
            clipped = cuts(signal, minimum, grid[v], cfg["noise_clip"]) if boundaries else []
            endpoints = [0, *boundaries, len(signal)]
            for j, i in enumerate(boundaries, 1):
                support = [k for k, path in paths.items() if any(abs(b - i) <= tolerance for b in path)]
                robust = any(abs(b - i) <= tolerance for b in clipped)
                # Difference segments share the level at their common edge. Each step is counted once.
                left = endpoints[j - 1]
                right = endpoints[j + 1]
                before = summarize(rows[left : i + offset])
                after = summarize(rows[i : right + offset])
                delta = float(signal[i:right].mean() - signal[left:i].mean())
                meaning = "mean shift candidate"
                if offset:
                    corroborated = (after.step_sd - before.step_sd) * delta > 0
                    meaning = (
                        "change variability and step SD move together"
                        if corroborated
                        else "absolute changes shift without SD corroboration"
                    )
                found.append(
                    Candidate(
                        period=rows[i + offset].period,
                        channel=channel,
                        before=before,
                        after=after,
                        penalty=grid[v],
                        multiplier=v,
                        primary=v == cfg["primary"],
                        supported_at=support,
                        clipped_match=robust,
                        sensitivity="stable" if robust and len(support) == len(grid) else "sensitive",
                        statistic_change=delta,
                        interpretation=meaning,
                    )
                )
    return Segment(
        span=span,
        used=True,
        reason=None,
        penalty_grid=penalties,
        autocorrelation=lags,
        candidates=found,
        rolling=rolling(rows, minimum),
    )


def analyze(target, evidence=None):
    e = evidence or Evidence()
    data = e.load(target)
    d = data.source
    cfg = e.cfg["breaks"]
    spec = e.cfg["targets"][target]
    check(cfg["primary"] in cfg["multipliers"])
    method = "break_gdp" if d.frequency == "Q" else "break_cpi"
    policy = e.policy[method]
    gate = e.gates[d.country, method]
    minimum = policy["recent"]
    required = policy["train"] + policy["holdout"]
    check(gate["status"] in ("CONDITIONAL", "READY_PSEUDO_REALTIME"))
    change = date.fromisoformat(spec["change"]) if "change" in spec else None
    meta = (
        MethodChange(
            period=change,
            mixed_through=shift_month(change, 11),
            basis="Official linked CPI headline, basket transition",
            documentation=spec["documentation"],
        )
        if change
        else None
    )
    check(gate["status"] != "CONDITIONAL" or meta is not None)
    spans, excluded = partition(data.points, 3 if d.frequency == "Q" else 1, change)
    results = [segment(s, minimum, required, cfg, d.frequency) for s in spans]
    check(any(s.used for s in results), "no eligible historical segment")
    return Study(
        provenance=e.provenance(d),
        target=target,
        min_segment=minimum,
        minimum_span=required,
        settings=cfg,
        methodology=meta,
        excluded_mixed=excluded,
        segments=results,
        warnings=(
            "Offline look-ahead inside the selected history. No past alert or causal attribution.",
            "Overlapping YoY changes are serially dependent. Stability is not significance.",
        ),
    )
