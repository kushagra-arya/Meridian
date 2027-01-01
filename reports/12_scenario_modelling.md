# 12 · Conditional US real GDP scenarios

**Research only. No causal identification, policy advice or investment signal.** The sign of the funds coefficient changes across training windows and lag choices. The baseline improves on persistence over the full historical exercise but loses at every horizon for targets from 2023 onward. Keep both comparisons in view.

At the 2026-12-27 cutoff, holding the effective funds rate 50 basis points above the flat baseline for four closing months changes the fitted 2027 Q4 GDP growth rate by **+0.0091 pp**. The paired 95% simulation range for this difference is [-0.1249, +0.1435] pp. It spans zero. This conditional association is too uncertain to support a directional policy conclusion.

## Scope and evidence

India unavailable. 14 quarterly GDP YoY, 31 monthly total IIP YoY and 1 fortnightly credit growth observations. 0 approved alignments. Need 80 training and 16 holdouts. No Indian scenario was fitted. Other economies lack approved aligned data.

The [readiness matrix](07_data_coverage_decision.md) lists a conditional US design. This study checks the required lag, rank, support and collinearity. [Earlier US GDP evaluation](08_nowcast_evaluation.md) used first prints and a shorter vintage panel. The [monthly forecasts](09_forecast_evaluation.md) showed that even validation winners can lose to persistence. Neither module supplies outcomes or future inputs here.

| Source and ID | Frequency | Native measure used | Adjustment | First through latest | n | Gaps |
|---|---|---|---|---|---:|---:|
| FRED / BEA GDP · GDPC1 | Q | Real GDP YoY %, chained 2017 USD SAAR levels | SAAR | 2001-01-01 to 2026-07-01 | 103 | 0 |
| FRED / BLS Employment Situation · PAYEMS | M | Nonfarm payroll YoY %, employment levels | SA | 2001-01-01 to 2026-11-01 | 311 | 0 |
| FRED / Board H.15 · FEDFUNDS | M | Effective rate %, monthly average | NSA | 2000-01-01 to 2026-11-01 | 323 | 0 |

The target is US calendar-quarter YoY percent growth. All 102 aligned training rows, 2001 Q2 through 2026 Q3, precede implementation. No upsampling or interpolation. The close of a quarter means its last calendar month's published series, including the **monthly average** effective funds rate. This is distinct from a daily policy target.

## Estimated bridge and baseline

For quarter t, the estimated equation in natural units is

`GDP[t] = 0.843950 +0.653207 GDP[t−1] -0.141844 payroll[t−1] +0.007733 funds[t−1] + error[t]`

GDP and payroll enter as YoY rates and funds as a percent level. Training-only standardized Ridge minimizes mean squared error plus 0.1 times the squared standardized slopes. The intercept is unpenalized. Variance inflation factors are 2.58 for GDP, 2.62 for payroll and 1.03 for funds. The estimated GDP lag has magnitude below one. Residual SD is 1.638 pp and lag-one residual correlation is 0.034.

A shared 2026 Q4 bridge of 2.317% uses observed prior-quarter inputs. It is a model calculation and remains separate from the first-print nowcast. The flat path carries November 2026 payroll growth of 0.480% and effective funds of 3.88% into each unobserved closing month. No future GDP, later payroll or rate realization enters the recursion. A December 31 implementation is a hypothetical December monthly value because December is already in progress.

| Target | Flat GDP YoY | Flat 80% | Flat 95% | +50 bp once | +50 bp held | Payroll −0.5 pp from March close | Custom payroll path |
|---|---:|---|---|---:|---:|---:|---:|
| 2027 Q1 | 2.3195 | [1.09, 3.76] | [-2.64, 4.54] | 2.3234 | 2.3234 | 2.3195 | 2.3550 |
| 2027 Q2 | 2.3210 | [0.61, 3.94] | [-3.90, 5.56] | 2.3236 | 2.3274 | 2.3920 | 2.4151 |
| 2027 Q3 | 2.3220 | [0.64, 4.13] | [-3.69, 6.21] | 2.3237 | 2.3301 | 2.4393 | 2.4189 |
| 2027 Q4 | 2.3227 | [-0.24, 4.22] | [-3.73, 5.96] | 2.3238 | 2.3318 | 2.4702 | 2.3860 |

All columns are GDP growth in percent. The payroll association is negative conditional on lagged GDP. Payroll and output co-move and can respond to the same shocks. This coefficient does not establish that weaker employment raises output. [Inputs](../config/scenario_examples.json) and [exported paths and intervals](12_scenario_paths.csv) are separate from official forecasts and actuals.

## Expanding-window diagnostic

Each cutoff is the end of the bridge quarter, starting June 2021. Latest-revised observations enter after a hypothetical complete following month. Start with 80 aligned training rows, rebuild preprocessing and coefficients using earlier GDP, freeze second-month exposures and simulate forward. The first outcome is one quarter after the bridge and two quarters beyond the last observed GDP. Persistence holds the last observed growth rate flat. Horizons iterate the one-quarter relationship. Errors are forecast minus revised actual, in percentage points.

| h | Last cutoff | n | MAE | RMSE | Bias | Persistence MAE | Persistence RMSE | MAE skill | 80% coverage / width | 95% coverage / width |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1 | 2026-06-30 | 21 | 0.838 | 1.224 | -0.507 | 1.140 | 1.946 | 26.5% | 90.5% / 3.56 | 95.2% / 8.33 |
| 2 | 2026-03-31 | 20 | 1.030 | 1.482 | -0.699 | 1.452 | 2.500 | 29.1% | 85.0% / 4.72 | 95.0% / 10.97 |
| 3 | 2025-12-31 | 19 | 1.132 | 1.479 | -0.788 | 1.608 | 2.816 | 29.6% | 94.7% / 5.35 | 100.0% / 11.89 |
| 4 | 2025-09-30 | 18 | 1.138 | 1.455 | -0.932 | 1.579 | 2.847 | 27.9% | 100.0% / 5.68 | 100.0% / 11.87 |

The [forecast and error history](12_scenario_holdout.csv) includes overlapping targets. The exercise is pseudo-real-time. The archive does not establish the full historical release sequence. These diagnostics test prediction under the flat path only. Counterfactual GDP is never observable.

| h | Through 2022 n | Model / persistence MAE | 2023 onward n | Model / persistence MAE |
|---|---:|---|---:|---|
| 1 | 6 | 1.353 / 2.952 | 15 | 0.632 / 0.416 |
| 2 | 5 | 1.601 / 4.349 | 15 | 0.839 / 0.486 |
| 3 | 4 | 1.610 / 4.975 | 15 | 1.005 / 0.711 |
| 4 | 3 | 0.985 / 4.928 | 15 | 1.169 / 0.910 |

The early comparison is unusually small. The aggregate advantage is sensitive to these large earlier errors. Treat the engine as a conditional research tool only.

## Bounds and stability

The admissible deviation intersects the empirical 2.5th–97.5th percentiles of changes between closing months with observed level support and fixed safety caps. Step reversals and the first change from the last observed close must also stay inside historical changes. A warning flags levels outside the central 90%. Only one exposure can change at a time.

| Variable | Level support % | Permitted offset pp | Observed step range pp |
|---|---|---|---|
| payroll | -8.729 to 5.919 | -1.50000 to 1.50000 | -9.128 to 10.335 |
| funds | 0.070 to 5.330 | -1.00000 to 0.78425 | -1.650 to 1.540 |

Historical fits rejected by the unpenalized stability check numbered 1 of 21. The penalty follows the earlier Ridge convention. Specification diagnostics informed the choice, so the exercise is exploratory. Across historical and current Ridge fits, the own lag ranges from 0.653 to 0.883, payroll from -0.275 to -0.026 and funds from -0.067 to 0.011. Changing the exposure lag to two quarters uses 101 rows. Both specifications keep one GDP lag.

| Sustained change in pp | One-lag GDP difference at h4 | Two-lag GDP difference at h4 |
|---|---:|---:|
| payroll -0.50 | +0.16728 | +0.06721 |
| payroll +0.25 | -0.08364 | -0.03360 |
| payroll +0.50 | -0.16728 | -0.06721 |
| funds -0.50 | -0.00912 | +0.02960 |
| funds +0.25 | +0.00456 | -0.01480 |
| funds +0.50 | +0.00912 | -0.02960 |

Linearity makes proportional responses mechanical. They are associations conditional on the regressors. Monetary policy responds to the outlook. Fiscal changes, prices, global demand and other confounders are omitted. No structural identification or feedback equation is assumed. A VAR was deferred to keep the sample-to-parameter ratio defensible.

## Uncertainty and reproduction

Each origin samples 1500 contiguous-block bootstrap paths with seed 12041. Blocks contain four adjacent regression rows or centered residuals. Coefficients are re-estimated from the row blocks. Independent residual blocks enter the bridge and recursive steps. Matched random draws cancel the common shocks in the path difference. The paired difference therefore reflects parameter uncertainty conditional on fixed paths. Absolute paths also include innovation risk. Current nonstationary bootstrap draws (0.07%) remain in the bounded simulation. Wide ranges, structural change, overlapping annual rates and weak parameter stability limit confidence. No coverage guarantee applies.

[Method and CLI](../docs/SCENARIOS.md) · [Settings](../config/scenarios.yaml) · [Input schema](../docs/scenario_spec.schema.json) · [Result schema](../docs/scenario_result.schema.json)

- Model `us-conditional-v1` · `1a4bacc3cfefedeb220032f58bcbe48c5bcea9cacc1105decbedd2f4c56516aa`
- Snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`
- Rebuild using `python -m meridian.models.scenarios evaluate`
