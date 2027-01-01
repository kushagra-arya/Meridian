"""Study tables generated only from validated monthly results."""

import csv
import io
from pathlib import Path

from meridian.backfill.archive import atomic

REPORT = Path("reports/09_forecast_evaluation.md")
OUTLOOK = Path("reports/09_forecast_outlook.md")
NAMES = {
    "usa_cpi": "US CPI YoY",
    "ind_cpi": "India CPI YoY",
    "usa_ip": "US IP YoY",
    "usa_unemployment": "US unemployment",
}
METHODS = {
    "persistence": "Persistence",
    "mean": "Mean",
    "seasonal_naive": "Seasonal naive",
    "elastic_net": "Elastic Net",
    "ets": "ETS",
    "lightgbm": "LightGBM",
}


def pct(value):
    return "—" if value is None else f"{100 * value:.1f}%"


def display(value):
    return "—" if value is None else f"{value:.3f}"


def csv_file(name, rows):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(
        buf, fieldnames=list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n"
    )
    w.writeheader()
    w.writerows(rows)
    atomic(Path("reports") / name, buf.getvalue().encode("utf8"))


def write_evaluation(studies):
    series = {s.registry.name: s.registry for s in studies}
    wins = sum(s.results[s.champion].mae < s.results["persistence"].mae for s in studies)
    losses = ", ".join(
        f"{NAMES[s.registry.name]} {s.horizon}M"
        for s in studies
        if s.results[s.champion].mae > s.results["persistence"].mae
    )
    baselines = ", ".join(
        f"{NAMES[s.registry.name]} {s.horizon}M ({METHODS[s.champion]})"
        for s in studies
        if s.champion in ("mean", "seasonal_naive", "persistence")
    )
    lines = [
        f"""# 09 · Monthly forecast evaluation

**All twelve studies are pseudo-real-time.** They use observed, latest-revised history with a hypothetical one-month embargo. No monthly combination has enough verified release vintages to interpret these results as a real-time track record. [Latest issues](09_forecast_outlook.md) and backtests are separate.

The validation selections beat persistence on {wins} of {len(studies)} final comparisons by MAE. **Persistence had lower error for {losses or "no horizon"}.** Treat any such selections as experimental. Simple baselines won validation for {baselines or "no horizon"}. Model selection stayed frozen after validation.

## Sources and timing

Forecasts at the close of month o predict o+h using observed values only through o−1. Thus a one-month forecast is two months beyond the last known reading. US and Indian CPI and US IP forecast YoY directly. US unemployment is the seasonally adjusted rate. Errors are percentage points.

| Target | Source | Base | Adjustment | Valid target span | Valid n | Missing months |
|---|---|---|---|---|---:|---|"""
    ]
    for name, r in series.items():
        gaps = ", ".join(f"{t:%Y-%m}" for t in r.missing) or "None"
        source = r.attribution.replace("|", "/")
        if r.provider_code not in source:
            source += " / " + r.provider_code
        lines.append(
            f"| {NAMES[name]} | {source} | {r.base or '—'} | "
            f"{r.adjustment} | {r.start:%Y-%m} to {r.end:%Y-%m} | {r.usable} | {gaps} |"
        )
    lines.append("""
US selection origins run January 2015–December 2017. Calibration runs July 2018–December 2021. Testing starts July 2022. India uses January 2019–December 2020, July 2021–June 2023 and January 2024 onward respectively. Six unscored months between blocks allow all labels to mature. India’s selection and calibration folds are internal to the initial 120-month history and begin with 60 observations. Only the outer test is evidence against the readiness minimum.

The missing US October 2025 release leaves both October 2025 and October 2026 CPI YoY undefined. The last eligible CPI and unemployment hindcast origins precede this gap under the 12-month continuity rule. India relies on MoSPI’s official linked Combined CPI. The January 2025 basket change falls inside its test. Separate current-basket validation is unavailable.

## Untouched test by horizon

The origin column gives first and last eligible information months. The [full origin log](09_forecast_timeline.csv) includes scored dates, training lengths, last usable labels and errors. n counts eligible predictions, with dependence from overlapping horizons.

| Target | h | Origins | n | Selected | MAE | RMSE | Bias | Persist MAE | Skill | Direction (n) |
|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|""")
    timeline = []
    models = []
    for study in studies:
        name = study.registry.name
        h = study.horizon
        test = [r for r in study.rows if r.split == "test"]
        champion = study.champion
        m = study.results[champion]
        base = study.results["persistence"]
        lines.append(
            f"| {NAMES[name]} | {h} | {test[0].origin:%Y-%m} to {test[-1].origin:%Y-%m} | "
            f"{m.n} | {METHODS[champion]} | {m.mae:.3f} | {m.rmse:.3f} | {m.bias:+.3f} | "
            f"{base.mae:.3f} | {pct(m.skill)} | {pct(m.direction)} ({m.direction_n}) |"
        )
        for row in study.rows:
            record = {
                "study_id": study.study_id,
                "name": name,
                "horizon": h,
                "split": row.split,
                "type": row.series_type,
                "origin": row.origin,
                "known_through": row.last_known,
                "train_n": row.known_n,
                "pairs": row.training_pairs,
                "last_training_label": row.last_training_label,
                "target": row.target,
                "realization_type": row.realization_type,
                "actual": row.actual,
                "selected": champion,
            }
            for k, p in row.predictions.items():
                record[k] = p
                record[k + "_error_pp"] = p - row.actual
            if row.split == "test":
                for band in study.calibration:
                    bounds = band.bounds(
                        row.predictions[champion], rate=study.registry.transform == "level"
                    )
                    if bounds:
                        record[f"lower_{band.level}"], record[f"upper_{band.level}"] = bounds
            timeline.append(record)
        for split, metrics in (("validation", study.selection), ("test", study.results)):
            for k, v in metrics.items():
                models.append(
                    {
                        "study_id": study.study_id,
                        "target": name,
                        "horizon": h,
                        "split": split,
                        "method": k,
                        "selected": k == champion,
                        **v.model_dump(),
                    }
                )
    lines.append("""
Bias is forecast minus actual. Skill is one minus the ratio of model MAE to persistence MAE. Direction scores changes relative to the last known target, excluding flat actual or predicted changes. For the complete ladder, including simple exponential smoothing, see [all validation and test scores](09_forecast_models.csv).

## Fixed calibration error bands

The radius uses the absolute held-out error at rank ceil((n+1) × coverage) separately for every selected model and horizon. Require 19 calibration errors at 80% and 39 at 95% to avoid relying on a single maximum. India has 24 errors, so 95% is withheld. Widths respect the physical lower bound on growth and the 0–100 unemployment range. These are exploratory historical bands with dependent errors.

| Target | h | Calibration n | 80% coverage | Width | 95% coverage | Width |
|---|---:|---:|---:|---:|---:|---:|""")
    for s in studies:
        a, b = s.coverage
        lines.append(
            f"| {NAMES[s.registry.name]} | {s.horizon} | {s.calibration[0].n} | "
            f"{pct(a.coverage)} | {display(a.mean_width)} | {pct(b.coverage)} | {display(b.mean_width)} |"
        )
    lines.append("""
US calibration includes the exceptional 2020–21 movements. Very wide IP and unemployment ranges cover the test at the cost of low precision. India’s six-month CPI band undercovers. Treat both extremes as warnings about transport across economic periods.

## Stability by target year

Entries show selected MAE / persistence MAE in pp, with n in parentheses. Calendar years at the edges are incomplete. Comparisons across years can involve different target months.
""")
    years = sorted({y for s in studies for y in s.subperiods})
    lines += ["| Target | h | " + " | ".join(years) + " |", "|---|---:|" + "---:|" * len(years)]
    for s in studies:
        cells = []
        for y in years:
            sub = s.subperiods.get(y)
            cells.append(
                f"{sub[s.champion].mae:.2f} / {sub['persistence'].mae:.2f} ({sub[s.champion].n})"
                if sub
                else "—"
            )
        lines.append(f"| {NAMES[s.registry.name]} | {s.horizon} | " + " | ".join(cells) + " |")
    lines.append("""
## Development diagnostics and scope

These are descriptive checks on the first validation training prefix. Lag correlations compare exact calendar pairs. Mean shift is the second-half mean minus the first-half mean in percentage points. Persistence and level shifts motivate a direct change model. No stationarity claim follows from these checks.

| Target | Lag 1 | Lag 12 | Half mean shift | SD |
|---|---:|---:|---:|---:|""")
    for s in studies:
        if s.horizon == 1:
            lines.append(
                f"| {NAMES[s.registry.name]} | "
                + " | ".join(
                    display(s.diagnostics[k]) for k in ("lag1", "lag12", "half_mean_shift_pp", "sd")
                )
                + " |"
            )
    lines.append(f"""
Selection minimizes validation MAE with a 3% tolerance favoring simpler methods. The US uses a small single-threaded LightGBM challenger. India lacks 140 direct training pairs at the first selection origin and uses the smaller ladder. No future exogenous values, projections or imputed targets enter any fold.

India IIP has only 31 usable growth observations. India unemployment and the remaining economies lack approved monthly targets. The readiness matrix has a US current-quarter nowcast gate only. A next-quarter GDP forecast remains disabled until independently screened.

Version `{studies[0].version}` · [Specification](../config/monthly_forecast.yaml) · [Methods and commands](../docs/MONTHLY_FORECASTS.md) · [Readiness](07_data_coverage_decision.md)

Study snapshots {", ".join(sorted({s.registry.snapshot_id for s in studies}))}. Each study ID resolves to its training, calibration and evaluation metadata in the private local store.
""")
    csv_file("09_forecast_models.csv", models)
    csv_file("09_forecast_timeline.csv", timeline)
    atomic(REPORT, "\n".join(lines).encode("utf8"))


def write_outlook(sequences):
    lines = [
        f"""# 09 · MERIDIAN monthly research forecasts

Information cutoff **{sequences[0].cutoff}**. Each issued estimate uses observations through the preceding calendar month. Horizons count forward from the cutoff month. These are MERIDIAN estimates in percent from latest-revised history. See [test performance](09_forecast_evaluation.md) before use.

| Target | Month | h | Validation choice | Estimate | Persistence | 80% | 95% |
|---|---|---:|---|---:|---:|---|---|"""
    ]

    def fmt(interval):
        return "Withheld" if interval is None else f"[{interval[0]:.2f}, {interval[1]:.2f}]"

    for seq in sequences:
        for f in seq.forecasts:
            lines.append(
                f"| {NAMES[seq.name]} | {f.target:%Y-%m} | {f.horizon} | {METHODS[f.champion]} | "
                f"{f.point:.2f} | {f.persistence:.2f} | {fmt(f.range80)} | {fmt(f.range95)} |"
            )
    for seq in sequences:
        if seq.withheld:
            lines.append(
                f"\n**{NAMES[seq.name]} withheld** for {', '.join(seq.withheld)} months. "
                + ". ".join(sorted(set(seq.withheld.values())))
            )
    lines.append("""
US unemployment estimates are experimental. Persistence had lower test MAE at all horizons. US ranges are unusually wide due to the calibration window. India uses the official CPI link across a basket change. Its 95% ranges lack calibration support. All bands have uncertain future coverage. There are no future external assumptions beyond the reporting convention.

[Reproduction and private record IDs](../docs/MONTHLY_FORECASTS.md)
""")
    atomic(OUTLOOK, "\n".join(lines).encode("utf8"))
