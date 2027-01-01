"""Portable exports of conditional paths and their chronological diagnostics."""

from csv import DictWriter
from io import StringIO
from pathlib import Path
from statistics import fmean

from meridian.backfill.archive import atomic
from meridian.ingest.contracts import check, shift_month

from .contracts import Result, Spec, Unavailable
from .engine import sensitivity
from .model import fit

REPORT = Path("reports/12_scenario_modelling.md")


def quarter(t):
    return f"{t.year} Q{(t.month - 1) // 3 + 1}"


def csv_bytes(rows):
    buf = StringIO(newline="")
    w = DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf8")


def export_rows(spec, result):
    rows = []
    for s in result.steps:
        item = {
            "scenario": spec.name,
            "input_id": result.spec_id,
            "run_id": result.run_id,
            "snapshot": result.snapshot_id,
            "model_id": result.model_id,
            "cutoff": result.cutoff,
            "type": result.record_type,
            "variable": spec.variable,
            "implementation": spec.implementation,
            "kind": spec.kind,
            "unit": spec.unit,
            "gdp_unit": "percent YoY",
            "difference_unit": "pp",
        }
        for key, value in s.model_dump().items():
            if isinstance(value, dict):
                item.update({key + "_" + k: v for k, v in value.items()})
            else:
                item[key] = value
        rows.append(item)
    return rows


def write(engine):
    a = engine.archive
    if engine.reason:
        atomic(
            REPORT,
            (
                "# 12 · Scenario study unavailable\n\n" + engine.reason + "\n\n" + a.india + "\n"
            ).encode(),
        )
        return engine.status()
    specs = engine.examples()
    results = {s.name: engine.run(s) for s in specs}
    ref = results["unchanged"]
    check(all(s.delta_pp.point == s.delta_pp.lower95 == s.delta_pp.upper95 == 0 for s in ref.steps))
    analysis = sensitivity(engine.panel, a.cfg)
    trials = engine.trials
    m = engine.estimate
    exp = results["funds_held"].steps[-1]
    rows = []
    for trial in trials:
        r = trial.model_dump(exclude={"estimate", "baseline"})
        r.update(trial.baseline.model_dump())
        r.update(
            {
                "train_end": trial.estimate.last_target,
                "training_n": trial.estimate.n,
                "gdp_lag": trial.estimate.gdp,
                "payroll": trial.estimate.payroll,
                "funds": trial.estimate.funds,
                "error_pp": trial.baseline.point - trial.actual,
                "persistence_error_pp": trial.persistence - trial.actual,
            }
        )
        rows.append(r)
    atomic(Path("reports/12_scenario_holdout.csv"), csv_bytes(rows))
    atomic(
        Path("reports/12_scenario_paths.csv"),
        csv_bytes([row for s in specs for row in export_rows(s, results[s.name])]),
    )
    for cls in (Spec, Result):
        import json

        atomic(
            Path("docs") / ("scenario_" + cls.__name__.lower() + ".schema.json"),
            (json.dumps(cls.model_json_schema(), indent=2) + "\n").encode(),
        )
    lines = [
        f"""# 12 · Conditional US real GDP scenarios

**Research only. No causal identification, policy advice or investment signal.** The sign of the funds coefficient changes across training windows and lag choices. The baseline improves on persistence over the full historical exercise but loses at every horizon for targets from 2023 onward. Keep both comparisons in view.

At the {ref.cutoff} cutoff, holding the effective funds rate 50 basis points above the flat baseline for four closing months changes the fitted {quarter(exp.quarter)} GDP growth rate by **{exp.delta_pp.point:+.4f} pp**. The paired 95% simulation range for this difference is [{exp.delta_pp.lower95:+.4f}, {exp.delta_pp.upper95:+.4f}] pp. It spans zero. This conditional association is too uncertain to support a directional policy conclusion.

## Scope and evidence

{a.india} No Indian scenario was fitted. Other economies lack approved aligned data.

The [readiness matrix](07_data_coverage_decision.md) lists a conditional US design. This study checks the required lag, rank, support and collinearity. [Earlier US GDP evaluation](08_nowcast_evaluation.md) used first prints and a shorter vintage panel. The [monthly forecasts](09_forecast_evaluation.md) showed that even validation winners can lose to persistence. Neither module supplies outcomes or future inputs here.

| Source and ID | Frequency | Native measure used | Adjustment | First through latest | n | Gaps |
|---|---|---|---|---|---:|---:|"""
    ]
    for src in a.sources:
        unit = {
            "GDPC1": "Real GDP YoY %, chained 2017 USD SAAR levels",
            "PAYEMS": "Nonfarm payroll YoY %, employment levels",
            "FEDFUNDS": "Effective rate %, monthly average",
        }[src.code]
        lines.append(
            f"| {src.attribution} · {src.code} | {src.frequency} | {unit} | {src.adjustment} | "
            f"{src.start} to {src.end} | {src.observed} | {src.missing} |"
        )
    lines.append(f"""
The target is US calendar-quarter YoY percent growth. All {m.n} aligned training rows, {quarter(m.first_target)} through {quarter(m.last_target)}, precede implementation. No upsampling or interpolation. The close of a quarter means its last calendar month's published series, including the **monthly average** effective funds rate. This is distinct from a daily policy target.

## Estimated bridge and baseline

For quarter t, the estimated equation in natural units is

`GDP[t] = {m.intercept:.6f} {m.gdp:+.6f} GDP[t−1] {m.payroll:+.6f} payroll[t−1] {m.funds:+.6f} funds[t−1] + error[t]`

GDP and payroll enter as YoY rates and funds as a percent level. Training-only standardized Ridge minimizes mean squared error plus {m.penalty} times the squared standardized slopes. The intercept is unpenalized. Variance inflation factors are {m.vif["gdp"]:.2f} for GDP, {m.vif["payroll"]:.2f} for payroll and {m.vif["funds"]:.2f} for funds. The estimated GDP lag has magnitude below one. Residual SD is {m.residual_sd:.3f} pp and lag-one residual correlation is {m.residual_acf1:.3f}.

A shared {quarter(ref.bridge_quarter)} bridge of {ref.bridge.point:.3f}% uses observed prior-quarter inputs. It is a model calculation and remains separate from the first-print nowcast. The flat path carries {ref.anchor_month:%B %Y} payroll growth of {engine.panel.anchor[0]:.3f}% and effective funds of {engine.panel.anchor[1]:.2f}% into each unobserved closing month. No future GDP, later payroll or rate realization enters the recursion. A December 31 implementation is a hypothetical December monthly value because December is already in progress.

| Target | Flat GDP YoY | Flat 80% | Flat 95% | +50 bp once | +50 bp held | Payroll −0.5 pp from March close | Custom payroll path |
|---|---:|---|---|---:|---:|---:|---:|""")
    for i, s in enumerate(ref.steps):
        b = s.baseline
        values = " | ".join(
            f"{results[k].steps[i].scenario.point:.4f}"
            for k in ("funds_once", "funds_held", "lighter_payroll_growth", "payroll_path")
        )
        lines.append(
            f"| {quarter(s.quarter)} | {b.point:.4f} | [{b.lower80:.2f}, {b.upper80:.2f}] | "
            f"[{b.lower95:.2f}, {b.upper95:.2f}] | {values} |"
        )
    lines.append("""
All columns are GDP growth in percent. The payroll association is negative conditional on lagged GDP. Payroll and output co-move and can respond to the same shocks. This coefficient does not establish that weaker employment raises output. [Inputs](../config/scenario_examples.json) and [exported paths and intervals](12_scenario_paths.csv) are separate from official forecasts and actuals.

## Expanding-window diagnostic

Each cutoff is the end of the bridge quarter, starting June 2021. Latest-revised observations enter after a hypothetical complete following month. Start with 80 aligned training rows, rebuild preprocessing and coefficients using earlier GDP, freeze second-month exposures and simulate forward. The first outcome is one quarter after the bridge and two quarters beyond the last observed GDP. Persistence holds the last observed growth rate flat. Horizons iterate the one-quarter relationship. Errors are forecast minus revised actual, in percentage points.

| h | Last cutoff | n | MAE | RMSE | Bias | Persistence MAE | Persistence RMSE | MAE skill | 80% coverage / width | 95% coverage / width |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|""")
    for s in engine.scores:
        last = max(t.cutoff for t in trials if t.horizon == s.horizon)
        lines.append(
            f"| {s.horizon} | {last} | {s.n} | {s.mae:.3f} | {s.rmse:.3f} | {s.bias:+.3f} | "
            f"{s.persistence_mae:.3f} | {s.persistence_rmse:.3f} | {s.skill:.1%} | "
            f"{s.coverage80:.1%} / {s.width80:.2f} | {s.coverage95:.1%} / {s.width95:.2f} |"
        )
    lines.append("""
The [forecast and error history](12_scenario_holdout.csv) includes overlapping targets. The exercise is pseudo-real-time. The archive does not establish the full historical release sequence. These diagnostics test prediction under the flat path only. Counterfactual GDP is never observable.

| h | Through 2022 n | Model / persistence MAE | 2023 onward n | Model / persistence MAE |
|---|---:|---|---:|---|""")
    for h in range(1, 5):
        cells = []
        for early in (True, False):
            group = [t for t in trials if t.horizon == h and (t.quarter.year < 2023) == early]
            model = fmean(abs(t.baseline.point - t.actual) for t in group)
            simple = fmean(abs(t.persistence - t.actual) for t in group)
            cells.append(f"{len(group)} | {model:.3f} / {simple:.3f}")
        lines.append(f"| {h} | " + " | ".join(cells) + " |")
    lines.append("""
The early comparison is unusually small. The aggregate advantage is sensitive to these large earlier errors. Treat the engine as a conditional research tool only.

## Bounds and stability

The admissible deviation intersects the empirical 2.5th–97.5th percentiles of changes between closing months with observed level support and fixed safety caps. Step reversals and the first change from the last observed close must also stay inside historical changes. A warning flags levels outside the central 90%. Only one exposure can change at a time.

| Variable | Level support % | Permitted offset pp | Observed step range pp |
|---|---|---|---|""")
    for k, b in engine.bounds.items():
        lines.append(
            f"| {k} | {b.observed_min:.3f} to {b.observed_max:.3f} | {b.low_pp:.5f} to {b.high_pp:.5f} | "
            f"{b.step_min:.3f} to {b.step_max:.3f} |"
        )
    fits = [t.estimate for t in trials if t.horizon == 1] + [m]
    unstable = 0
    for q in [shift_month(t.cutoff, -2) for t in trials if t.horizon == 1]:
        try:
            fit(a.panel(q), a.cfg, penalty=0)
        except Unavailable:
            unstable += 1
    lines.append(f"""
Historical fits rejected by the unpenalized stability check numbered {unstable} of {len(fits)-1}. The penalty follows the earlier Ridge convention. Specification diagnostics informed the choice, so the exercise is exploratory. Across historical and current Ridge fits, the own lag ranges from {min(x.gdp for x in fits):.3f} to {max(x.gdp for x in fits):.3f}, payroll from {min(x.payroll for x in fits):.3f} to {max(x.payroll for x in fits):.3f} and funds from {min(x.funds for x in fits):.3f} to {max(x.funds for x in fits):.3f}. Changing the exposure lag to two quarters uses {analysis["2"]["fit"]["n"]} rows. Both specifications keep one GDP lag.

| Sustained change in pp | One-lag GDP difference at h4 | Two-lag GDP difference at h4 |
|---|---:|---:|""")
    for shock in analysis["1"]["delta_pp"]:
        lines.append(
            f"| {shock} | {analysis['1']['delta_pp'][shock][-1]:+.5f} | {analysis['2']['delta_pp'][shock][-1]:+.5f} |"
        )
    lines.append(f"""
Linearity makes proportional responses mechanical. They are associations conditional on the regressors. Monetary policy responds to the outlook. Fiscal changes, prices, global demand and other confounders are omitted. No structural identification or feedback equation is assumed. A VAR was deferred to keep the sample-to-parameter ratio defensible.

## Uncertainty and reproduction

Each origin samples {ref.bootstrap["draws"]} contiguous-block bootstrap paths with seed {ref.bootstrap["seed"]}. Blocks contain four adjacent regression rows or centered residuals. Coefficients are re-estimated from the row blocks. Independent residual blocks enter the bridge and recursive steps. Matched random draws cancel the common shocks in the path difference. The paired difference therefore reflects parameter uncertainty conditional on fixed paths. Absolute paths also include innovation risk. Current nonstationary bootstrap draws ({ref.bootstrap["unstable_fraction"]:.2%}) remain in the bounded simulation. Wide ranges, structural change, overlapping annual rates and weak parameter stability limit confidence. No coverage guarantee applies.

[Method and CLI](../docs/SCENARIOS.md) · [Settings](../config/scenarios.yaml) · [Input schema](../docs/scenario_spec.schema.json) · [Result schema](../docs/scenario_result.schema.json)

- Model `{ref.model_version}` · `{ref.model_id}`
- Snapshot `{ref.snapshot_id}`
- Rebuild using `python -m meridian.models.scenarios evaluate`
""")
    atomic(REPORT, "\n".join(lines).encode("utf8"))
    return {
        "report": str(REPORT),
        "model_id": engine.model_id,
        "runs": {name: r.run_id for name, r in results.items()},
    }
