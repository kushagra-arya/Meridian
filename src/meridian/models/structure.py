"""Offline study runner. Only the default full study publishes the shared report."""

import argparse
import csv
import io
import json
from collections import Counter
from importlib.metadata import version
from pathlib import Path

from meridian.backfill.archive import atomic, read, save, writer
from meridian.ingest.contracts import check, identity

from . import breaks, regimes
from .evidence import Evidence

ROOT = Path("data/models/structure")
REPORT = Path("reports/10_regimes_and_breaks.md")


def export(name, rows):
    b = io.StringIO(newline="")
    fields = list(dict.fromkeys(k for row in rows for k in row))
    w = csv.DictWriter(b, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    atomic(Path("reports") / name, b.getvalue().encode("utf8"))


def tables(r, studies):
    base = {
        "snapshot": r.provenance.snapshot_id,
        "cutoff": r.provenance.cutoff,
        "version": r.provenance.version,
    }
    export(
        "10_regime_intervals.csv",
        [dict(**base, country="USA", frequency="Q", **x.model_dump()) for x in r.intervals],
    )
    export("10_regime_transitions.csv", [{**base, **x.model_dump()} for x in r.transitions])
    rows = []
    for study in studies:
        src = study.provenance.sources[0]
        common = {
            **base,
            "target": study.target,
            "series_id": src.series_id,
            "frequency": src.frequency,
            "mode": study.mode,
            "min_length": study.min_segment,
        }
        for seg in study.segments:
            for b in seg.candidates:
                rows.append(
                    {
                        **common,
                        "method": study.detector,
                        **b.model_dump(exclude={"before", "after", "supported_at"}),
                        "supported_at": " ".join(map(str, b.supported_at)),
                        **{"before_" + k: v for k, v in b.before.model_dump().items()},
                        **{"after_" + k: v for k, v in b.after.model_dump().items()},
                    }
                )
        if study.methodology:
            rows.append(
                {
                    **common,
                    "method": "documented methodology",
                    "channel": "basket",
                    **study.methodology.model_dump(),
                }
            )
    export("10_break_records.csv", rows)


def render(r, studies, key):
    cur = r.current
    fwd = [x for x in r.history if x.phase == "forward_pseudo"]
    stability = r.stability
    lines = [
        f"""# 10 · Regimes and structural breaks

**US {cur.start.year} Q{cur.start.month // 3 + 1} — {cur.rule.replace("_", " ")}.** This is the latest complete GDP quarter visible on {r.provenance.cutoff}. Real GDP grew {cur.gdp:.2f}% YoY and quarter-end headline CPI rose {cur.cpi:.2f}% YoY. Their two-quarter average growth rates moved {cur.growth_change:+.2f} and {cur.inflation_change:+.2f} percentage points respectively. The label describes changes in growth rates. Positive output growth can coexist with a slowdown.

## Quarterly US states

BEA real GDP (GDPC1, chained 2017 USD SAAR) and BLS headline CPI (CPIAUCNS, NSA, 1982–84 base) come through FRED. Use quarter-end CPI with that quarter's GDP. Each YoY ratio uses exact earlier periods in the same definition. No GDP value is assigned to earlier months. Classification starts after two warm-up quarters. Both inputs were known locally by {cur.known_from} for the latest state. The open quarter has no result.

The training period runs from {r.training_start} to {r.training_end}. The {len(fwd)} later quarters run from {r.forward_start} to {cur.start}. Historical forward diagnostics use current revisions under the readiness study's assumed one-month delay. The archive cannot establish the historical classifications as issued in real time.

| Rule | Full history | Forward window |
|---|---:|---:|"""
    ]
    for name, n in sorted(r.counts["rule"].items()):
        lines.append(f"| {name.replace('_', ' ')} | {n} | {sum(x.rule == name for x in fwd)} |")
    lines.append(f"""
Use the change in the trailing two-quarter average of each YoY series. A change within ±{r.settings["threshold_pp"]:.2f} pp on either axis is near threshold. Missing lags leave a gap. In the forward window {stability["unchanged_share"]:.1%} of labels match the previous quarter. One-quarter and four-quarter windows agree with the primary rule on {stability["window_1"]:.1%} and {stability["window_4"]:.1%} of quarters respectively. Labels are sensitive to smoothing.

[Consecutive intervals](10_regime_intervals.csv) and [transition counts and probabilities](10_regime_transitions.csv) use adjacent quarters only. Probabilities divide each outgoing count by all observed exits and self-transitions from that state.

## Gaussian mixtures

The first 80 complete pairs determine clipping bounds (5th and 95th percentiles), means, scales and diagonal Gaussian mixtures. Each count uses three seeds and four starts per seed. Require convergence, at least 10% training prevalence per state, minimum cross-seed adjusted Rand index (ARI) of 0.75 and a BIC reduction of six versus a single component.

| Components | BIC | Min share | Min seed ARI | Converged | Support screen |
|---|---:|---:|---:|---|---|""")
    for d in r.candidates:
        ari = "—" if d.seed_ari is None else f"{d.seed_ari:.3f}"
        lines.append(
            f"| {d.k} | {d.bic:.2f} | {d.min_share:.1%} | {ari} | {d.converged} | {d.supported} |"
        )
    if not r.centers:
        lines.append(
            "\n**No multi-state model qualified.** The economic rule is the only issued classification. No model probabilities or fitted-state transition estimates are published."
        )
        if stability.get("rejected_k"):
            centroids = ", ".join(
                f"({a:+.2f}, {b:+.2f})" for a, b in stability["rejected_centroids_pp"]
            )
            lines.append(f"""
The rejected {stability["rejected_k"]}-component alternative had training counts {stability["rejected_training_counts"]} and forward counts {stability["rejected_forward_counts"]}. Its centroids in growth and inflation changes were {centroids} pp. The smaller group has too little support for an economic label. Across {stability["refits"]} expanding fits using only prior quarters, median shared-history ARI against the frozen fit was {stability["median_ari"]:.3f}, with a minimum of {stability["min_ari"]:.3f}.""")
    else:
        lines.append(
            f"\nAccepted {len(r.centers)} components. See the typed history for membership probabilities and centroid diagnostics."
        )
    lines.append("""
Unsupervised states have no official ground truth. A fitted membership probability would describe similarity to a statistical component. It cannot measure recession risk. No event labels enter fitting.

## Retrospective break screening

Ruptures PELT minimizes squared deviations from segment means on two separate unit-variance channels. The first uses raw YoY rates. The second uses absolute first differences of YoY rates as a variability proxy. Standard deviations of signed steps are reported separately for corroboration. Positive changes indicate greater average step size. Neither channel establishes a cause.

Minimum spans for screening are 56 quarters for GDP and 108 months for CPI. Every fitted segment requires 12 quarters or 24 months respectively. Penalties are 1.5, 3 and 6 times log of the channel length. A primary boundary is stable only with a match at all penalties and after separately clipping the outer 2% of each tail, within one quarter or three months. Overlapping annual changes create serial dependence. Sensitivity checks do not provide statistical significance.

| Target | Continuous span | n | Lag 1 YoY correlation | Candidate counts at low / primary / high |
|---|---|---:|---:|---|""")
    primary = []
    for s in studies:
        for seg in s.segments:
            span = seg.span
            counts = Counter(b.multiplier for b in seg.candidates)
            counts_text = (
                " / ".join(str(counts[x]) for x in s.settings["multipliers"])
                if seg.used
                else "Too short"
            )
            ac = seg.autocorrelation.get("mean")
            lines.append(
                f"| {s.target} | {span.first:%Y-%m} to {span.last:%Y-%m} | {span.n} | "
                f"{'—' if ac is None else round(ac, 3)} | {counts_text} |"
            )
            primary.extend((s, b) for b in seg.candidates if b.primary)
    lines.append("""
### Primary boundaries

Dates mark the first period in the new segment. Mean rows show average YoY percent. Variability rows show average absolute changes in percentage points. Step SD measures dispersion of signed changes. Adjacent difference segments share the boundary level, with no repeated change.

| Target | Start | Channel | Before | After | Step SD before / after | Penalty | Sensitivity |
|---|---|---|---:|---:|---:|---:|---|""")
    for s, b in primary:
        a, z = b.before, b.after
        metric = "mean_yoy" if b.channel == "mean" else "mean_absolute_step"
        lines.append(
            f"| {s.target} | {b.period} | {b.channel} | {getattr(a, metric):.2f} | {getattr(z, metric):.2f} | "
            f"{a.step_sd:.2f} / {z.step_sd:.2f} | {b.penalty:.2f} | {b.sensitivity} |"
        )
    lines.append(
        "\n### Rolling baseline\n\nLargest absolute difference between two adjacent minimum-length windows in each eligible run. The second window must be complete.\n"
    )
    for s in studies:
        for seg in s.segments:
            if seg.rolling:
                a = max(seg.rolling, key=lambda r: abs(r.delta_mean_pp))
                b = max(seg.rolling, key=lambda r: abs(r.delta_sd_pp))
                lines.append(
                    f"- {s.target} mean {a.delta_mean_pp:+.2f} pp at {a.split} (window through {a.window_end}), "
                    f"SD {b.delta_sd_pp:+.2f} pp at {b.split} (through {b.window_end})."
                )
    change = next(s.methodology for s in studies if s.target == "ind_cpi")
    lines.append(f"""
[All penalties and before/after summaries](10_break_records.csv) include sensitive boundaries. These offline results use observations on both sides and can move with new data. They are retrospective even with a cutoff. No historical alerts are inferred.

## Coverage limits

- **India CPI** uses MoSPI All India Combined on the official 2024 link. The [documented basket transition]({change.documentation}) begins {change.period}. All twelve 2025 cross-basket rates are excluded. Eleven current-basket changes are insufficient. Only January 2014 through December 2024 qualifies for descriptive screening.
- **US CPI** is missing October 2025 and October 2026 YoY. The gaps interrupt segmentation but leave quarter-end inflation intact.
- **India GDP** has 14 YoY quarters versus 56 required for breaks and 96 for regimes. The other eight countries lack approved paired national histories. [Coverage evidence](07_data_coverage_decision.md) governs these exclusions.

## Reproduction

Run `python -m meridian.models.structure` at the repository root. [Commands and data contract](../docs/ECONOMIC_STRUCTURE.md). The immutable local bundle is `data/models/structure/{key}.json`.

- Version `{r.provenance.version}`
- Warehouse `{r.provenance.snapshot_id}`
- Study `{key}`
""")
    return "\n".join(lines)


def run(only="both", as_of=None):
    check(only in ("both", "regimes", "breaks"))
    e = Evidence(as_of)
    r = regimes.analyze(e) if only != "breaks" else None
    studies = [breaks.analyze(k, e) for k in e.cfg["targets"]] if only != "regimes" else []
    payload = {
        "versions": {k: version(k) for k in ("numpy", "scikit-learn", "ruptures", "statsmodels")},
        "regimes": r.model_dump(mode="json") if r else None,
        "breaks": [s.model_dump(mode="json") for s in studies],
    }
    key = identity(payload)
    with writer(ROOT):
        path = ROOT / (key + ".json")
        if not path.exists():
            save(path, payload)
        saved = read(path)
        check(identity(saved) == key, "changed study artifact")
        if r:
            check(regimes.Result.model_validate(saved["regimes"]) == r)
        check([breaks.Study.model_validate(s) for s in saved["breaks"]] == studies)
        if only == "both" and as_of is None:
            tables(r, studies)
            atomic(REPORT, render(r, studies, key).encode("utf8"))
    return {
        "bundle": str(path),
        "rule": r.current.rule if r else None,
        "selected_k": len(r.centers) if r else None,
        "primary_breaks": {
            s.target: sum(b.primary for seg in s.segments for b in seg.candidates) for s in studies
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=("both", "regimes", "breaks"), default="both")
    parser.add_argument("--as-of")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.only, args.as_of), indent=2))
    except ValueError as exc:
        parser.error(str(exc))
