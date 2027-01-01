"""Deterministic study outputs. Aggregate evaluation is separate from cutoff-bound run receipts."""

import csv
import io
from pathlib import Path

from meridian.backfill.archive import atomic
from meridian.ingest.contracts import check

from .contracts import MODELS
from .engine import change_between
from .metrics import diagnostic, score
from .panel import VERSION, start_of_quarter

REPORT = Path("reports/08_nowcast_evaluation.md")
TIMELINE = Path("reports/08_nowcast_timeline.csv")


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"


def span(b):
    return "abstain" if b.lower is None else f"[{b.lower:.2f}, {b.upper:.2f}]"


def table(rows):
    lines = [
        "| Stage | Method | n | MAE | RMSE | Bias | Sign | Skill vs persist | Skill vs mean |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for stage in (1, 2, 3):
        group = [r for r in rows if r.stage == stage]
        for name in MODELS:
            s = score(group, name)
            lines.append(
                f"| M{stage} | {name} | {s.n} | {s.mae:.3f} | {s.rmse:.3f} | {s.bias:+.3f} | "
                f"{pct(s.direction_accuracy)} | {pct(s.mae_skill_persistence)} | {pct(s.mae_skill_average)} |"
            )
    return "\n".join(lines)


def csv_bytes(engine, rows):
    by_day = {r.cutoff: r for r in rows}
    result = []
    for t in sorted(engine.panel.eligibility):
        q = start_of_quarter(t)
        release = engine.panel.confirmed[q]
        row = {
            "quarter": q,
            "cutoff": t,
            "stage": 1 + t.month - q.month,
            "release": release,
            "days_to_release": (release - t).days,
            "split": "holdout" if q >= engine.panel.holdout else "development",
            "status": "skipped" if t in engine.skipped else "scored",
            "reason": engine.skipped.get(t, ""),
        }
        if t in by_day:
            r = by_day[t]
            run = engine.load_run(r.run_id)
            row.update(
                train_quarters=r.training_n,
                train_start=run.training_start,
                train_end=run.training_end,
                payroll_month=run.features.payroll_period,
                qtd_months=len(run.features.qtd_months),
                actual_yoy=r.actual.value,
                run_id=r.run_id,
            )
            for model, value in r.estimates.items():
                row[model] = value
                row[model + "_error_pp"] = value - r.actual.value
            for b in run.intervals:
                row[f"lower_{b.nominal}"] = b.lower
                row[f"upper_{b.nominal}"] = b.upper
                row["prior_errors"] = b.calibration_n
        result.append(row)
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(
        buf, fieldnames=list(dict.fromkeys(k for row in result for k in row)), lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(result)
    return buf.getvalue().encode("utf8")


def generate(engine):
    rows, key = engine.backtest()
    p = engine.panel
    dev = [r for r in rows if r.split == "development"]
    test = [r for r in rows if r.split == "holdout"]
    current = [engine.infer("USA", p.current, t) for t in p.live["cuts"]]
    last = current[-1]
    change = change_between(current[-2], last)
    groups = [[r for r in test if r.stage == m] for m in (1, 2, 3)]
    skills = [score(g, "ridge").mae_skill_persistence for g in groups]
    lines = [
        f"""# 08 · US GDP nowcast evaluation

**Research estimate for 2026 Q4 as of {last.cutoff} — {last.point:.2f}% real GDP growth YoY.**
The last published quarter grew {last.features.gdp_yoy:.2f}% YoY in that information set. The current target has no first print in the archive. This is a historical reconstruction using verified ALFRED inputs. Processing timestamps are stored separately.

**Decision.** Keep persistence beside the experimental Ridge bridge. Its holdout MAE skill against persistence was {pct(skills[0])}, {pct(skills[1])} and {pct(skills[2])} in M1, M2 and M3. The sign and size of the advantage depend on the evaluation window. No method is promoted on these data.

## What was measured

- [Readiness](07_data_coverage_decision.md) approves US GDP with payrolls. [Catalogue](../config/series_catalog.yaml) target `{p.cfg["target"]}` maps to BEA GDPC1. Features and outcomes use the [ALFRED archive](07_us_vintage_origins.csv) and its [BEA first-release dates](../config/vintage_extension.yaml). The release and preceding date are checked in the provider records. The 2025 Q3 initial estimate appeared December 23.
- Each calendar quarter’s actual is 100 × (GDPC1 at t / GDPC1 at t−4 − 1) in the **same first-release vintage**. Billions of chained 2012 or 2017 dollars at SAAR depending on the vintage. The reference basis changed in 2023. Ratios stay within a basis. This is YoY growth, with no QoQ annualization.
- At each month-end, reconstruct the entire available training history back to 2003 from that exact cutoff. GDP history and payroll observations may include revisions already known then. No later snapshot, assumed publication lag, filled target or target-quarter GDP enters training. Training rows represent the history available to the forecaster at the origin. They are not separate first-print datasets for every pre-2022 quarter.
- GDP YoY lagged one quarter captures persistence. BLS PAYEMS is seasonally adjusted employment in thousands. Its YoY change captures recent labor demand. M1 uses the final payroll month before the quarter. M2 uses its first month and M3 its second. Each date and denominator must be present in the vintage. Even a newly observed later month cannot change this fixed mask. The quarter-to-date alternative averages available monthly payroll growth rates, never sums jobs. At M1 it uses the same prior-quarter anchor. At M2 it coincides with the primary input.
- An expanding fit uses complete prior quarters, with a minimum of 60 and four recent GDP/payroll alignments. A missing anchor or GDP lag forces abstention. Training counts after adding the GDP lag range from {min(r.training_n for r in rows)} to {max(r.training_n for r in rows)}. The [timeline CSV](08_nowcast_timeline.csv) gives exact cutoffs, release distances, sample sizes, predictions and signed errors for all methods. No comparable panel of post-quarter, pre-release predictor dates was verified.
- Only GDPC1 and PAYEMS enter the approved specification. IP and sales remain outside this experiment. Optional DFM and GDPNow benchmarking are disabled. A two-signal panel offers little support for another latent factor, and there is no matched first-print YoY GDPNow archive here.

## Design and holdout

[Specification](../config/gdp_nowcast.yaml) `{VERSION}` was fixed before scoring. The first five quarters, 2022 Q1–2023 Q1, are development observations. The final 14 quarters, 2023 Q2–2026 Q3, are the untouched comparison period. There was no search over hyperparameters or predictors. Stage-specific models refit each origin. Past evaluation quarters may enter a later training window only after GDP is available. No random split or random solver is used.

Persistence copies lagged GDP YoY. Average uses the same training quarters as Ridge. The lag-only variant drops PAYEMS. The primary model standardizes two columns with training means and population SDs, then minimizes mean squared error plus {p.cfg["ridge_penalty"]} times the squared coefficient norm, with an unpenalized intercept. PCA Ridge keeps one training-only principal component of that same standardized panel. With two columns the leading direction is proportional to (1, sign of the training correlation). The alternative QTD bridge changes only the monthly signal.

**{len(test)} test predictions across {len({r.actual.quarter for r in test})} distinct quarters.** MAE, RMSE and bias are percentage points. Error is estimate minus first print. Skill equals 1 − MAE / baseline MAE, so negative values mean worse accuracy. Sign accuracy compares nonzero YoY signs. All {len({r.actual.quarter for r in test if r.actual.value > 0})} holdout quarters had positive growth. Even an always-positive rule would score 100%. Repeated stages and overlapping four-quarter changes are dependent.

{table(test)}

PCA had the smallest holdout MAE at every stage. Its development errors were larger than lag-only Ridge at each stage. Choosing it now would reuse the test set. The primary model’s late-stage gains on the holdout reverse when earlier quarters enter the comparison. A later independent evaluation is needed before changing the specification.

### Development and full-window sensitivity

| Stage | Sample | n | Persistence MAE | Mean MAE | Lag Ridge MAE | Ridge MAE | PCA Ridge MAE | QTD Ridge MAE |
|---|---|---:|---:|---:|---:|---:|---:|---:|"""
    ]
    for m in (1, 2, 3):
        for label, data in (("Development", dev), ("All", rows)):
            sub = [r for r in data if r.stage == m]
            lines.append(
                f"| M{m} | {label} | {len(sub)} | "
                + " | ".join(f"{score(sub, k).mae:.3f}" for k in MODELS)
                + " |"
            )
    lines.append("""
## Interval diagnostics

For each primary prediction use only prior, same-stage absolute first-print errors released by the cutoff, including development errors. Radius is the sorted error at ceil((n+1) × nominal coverage), counting from one. Require nine residuals for 80% and nineteen for 95%. The 80% rule leaves at least two upper ranks including the selected rank. The first 95% radius uses the maximum. This expanding historical calibration has small, dependent samples and changing error distributions. It offers no guaranteed coverage.

| Stage | Nominal | Issued / test | Observed coverage | Mean width, pp |
|---|---:|---:|---:|---:|""")
    for m, group in enumerate(groups, 1):
        for index, level in enumerate((80, 95)):
            n, coverage, width = diagnostic(group, index)
            w = "—" if width is None else f"{width:.3f}"
            lines.append(f"| M{m} | {level}% | {n}/{len(group)} | {pct(coverage)} | {w} |")
    lines.append("""
Wide bands cover all scored 80% cases. This small sample gives little evidence of nominal calibration. No 95% interval had enough earlier errors to be tested. The December 95% range is an unvalidated sensitivity range.

## Q4 nowcast history

The longer verified panel ends September 30. Q4 uses its frozen training history through 2026 Q2, with 89 complete prior quarters per stage, and the shorter canonical GDPC1 and PAYEMS snapshots for updated inputs. The training and current US GDP levels use the same chained 2017 basis. This frozen-fit mode differs from expanding-window evaluation. December 26 also precedes month-end. The verified availability date limits the estimate.

| Cutoff | Stage | GDP lag YoY | Payroll month | Payroll YoY | Ridge YoY | Errors | 80% range | 95% range |
|---|---|---:|---|---:|---:|---:|---|---|""")
    for r in current:
        lines.append(
            f"| {r.cutoff} | M{r.stage} | {r.features.gdp_yoy:.3f} | {r.features.payroll_period:%Y-%m} | "
            f"{r.features.payroll_yoy:.3f} | {r.point:.3f} | {len(r.calibration_quarters)} | "
            f"{span(r.intervals[0])} | {span(r.intervals[1])} |"
        )
    lines.append(f"""
The latest estimate changed {change["point_change_pp"]:+.3f} pp from the preceding run. The mapping changed from M2 to M3 as the GDP vintage and payroll reference month changed. The intercept contributed a change of {change["intercept_change_pp"]:+.3f} pp. Changes in fitted GDP and payroll terms were {change["contribution_changes_pp"]["gdp_yoy"]:+.3f} and {change["contribution_changes_pp"]["payroll_yoy"]:+.3f} pp. These are model associations.

Latest intercept {last.intercept:.4f}%. Each standardized coefficient below is the fitted change in percentage points per training SD.

| Feature | Value | Z | Coefficient | Contribution, pp |
|---|---:|---:|---:|---:|""")
    for f in last.influences:
        lines.append(
            f"| {f.name} | {f.value:.4f} | {f.standardized_value:.4f} | {f.coefficient:.4f} | {f.contribution_pp:+.4f} |"
        )
    lines.append("\n## Exclusions\n")
    for t, reason in sorted(engine.skipped.items()):
        lines.append(f"- {t} — {reason}.")
    india = [p.screen["IND", i] for i in (1, 2, 3)]
    check(all(r["status"] == "BLOCKED" for r in india))
    lines.append(f"""
India remains **unavailable**. MoSPI’s fiscal year starts in April. Constant 2022–23 INR crore GDP has {india[0]["native_non_null"]} quarterly levels and {india[0]["transform_valid_periods"]} valid YoY changes. Seasonal adjustment is unconfirmed. Total IIP and GDP overlap for only {" / ".join(str(r["usable_periods"]) for r in india)} quarters by stage before timing checks. The minimum is 60 training quarters plus 12 holdouts. These local first-seen levels do not establish historical release chronology. No India model or pseudo-real-time score was produced.

## Primary error timeline

Each stage cell is the estimate followed by its signed error in parentheses. All entries use percent YoY or percentage-point errors. A dash means an ineligible date.

| Target | Split | First release | Actual | M1 | M2 | M3 |
|---|---|---|---:|---:|---:|---:|""")
    for q in sorted(p.confirmed):
        group = {r.stage: r for r in rows if r.actual.quarter == q}
        r = next(iter(group.values()))
        cells = []
        for m in (1, 2, 3):
            if m not in group:
                cells.append("—")
            else:
                value = group[m].estimates["ridge"]
                cells.append(f"{value:.2f} ({value - r.actual.value:+.2f})")
        lines.append(
            f"| {q.year} Q{(q.month - 1) // 3 + 1} | {r.split} | {r.actual.publication} | {r.actual.value:.2f} | "
            + " | ".join(cells)
            + " |"
        )
    lines.append(f"""
## Reproduce

Run `python -m meridian.models.nowcast backtest` and `python -m unittest discover -s tests` from the repository root with the local archive. [Commands and storage contract](../docs/GDP_NOWCAST.md).

- Warehouse snapshot `{p.snapshot}`
- ALFRED supplement manifest `{p.archive_hash}`
- Evaluation `{key}`
- Latest run `{last.run_id}`
- Latest fitted artifact `{last.artifact_id}`

The raw vintage archive, model parameters, dated run receipts and scored records stay under ignored local data paths. No external uploads.
""")
    atomic(TIMELINE, csv_bytes(engine, rows))
    atomic(REPORT, "\n".join(lines).encode("utf8"))
    return {
        "report": str(REPORT),
        "timeline": str(TIMELINE),
        "scored": len(rows),
        "skipped": len(engine.skipped),
        "holdout_origins": len(test),
        "evaluation": key,
        "latest_run": last.run_id,
    }
