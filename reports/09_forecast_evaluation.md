# 09 · Monthly forecast evaluation

**All twelve studies are pseudo-real-time.** They use observed, latest-revised history with a hypothetical one-month embargo. No monthly combination has enough verified release vintages to interpret these results as a real-time track record. [Latest issues](09_forecast_outlook.md) and backtests are separate.

The validation selections beat persistence on 9 of 12 final comparisons by MAE. **Persistence had lower error for US unemployment 1M, US unemployment 3M, US unemployment 6M.** Treat any such selections as experimental. Simple baselines won validation for India CPI YoY 6M (Mean). Model selection stayed frozen after validation.

## Sources and timing

Forecasts at the close of month o predict o+h using observed values only through o−1. Thus a one-month forecast is two months beyond the last known reading. US and Indian CPI and US IP forecast YoY directly. US unemployment is the seasonally adjusted rate. Errors are percentage points.

| Target | Source | Base | Adjustment | Valid target span | Valid n | Missing months |
|---|---|---|---|---|---:|---|
| US CPI YoY | FRED / BLS CPI / CPIAUCNS | 1982-84 | NSA | 2001-01 to 2026-11 | 309 | 2025-10, 2026-10 |
| India CPI YoY | MoSPI / NSO, All India Combined general CPI | 2024 | unknown | 2014-01 to 2026-11 | 155 | None |
| US IP YoY | FRED / Board G.17 / INDPRO | 2022 | SA | 2001-01 to 2026-11 | 311 | None |
| US unemployment | FRED / BLS Employment Situation / UNRATE | — | SA | 2000-01 to 2026-11 | 322 | 2025-10 |

US selection origins run January 2015–December 2017. Calibration runs July 2018–December 2021. Testing starts July 2022. India uses January 2019–December 2020, July 2021–June 2023 and January 2024 onward respectively. Six unscored months between blocks allow all labels to mature. India’s selection and calibration folds are internal to the initial 120-month history and begin with 60 observations. Only the outer test is evidence against the readiness minimum.

The missing US October 2025 release leaves both October 2025 and October 2026 CPI YoY undefined. The last eligible CPI and unemployment hindcast origins precede this gap under the 12-month continuity rule. India relies on MoSPI’s official linked Combined CPI. The January 2025 basket change falls inside its test. Separate current-basket validation is unavailable.

## Untouched test by horizon

The origin column gives first and last eligible information months. The [full origin log](09_forecast_timeline.csv) includes scored dates, training lengths, last usable labels and errors. n counts eligible predictions, with dependence from overlapping horizons.

| Target | h | Origins | n | Selected | MAE | RMSE | Bias | Persist MAE | Skill | Direction (n) |
|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|
| US CPI YoY | 1 | 2022-07 to 2025-10 | 39 | LightGBM | 0.407 | 0.538 | +0.223 | 0.516 | 21.1% | 84.6% (39) |
| US CPI YoY | 3 | 2022-07 to 2025-10 | 39 | Elastic Net | 0.438 | 0.510 | +0.146 | 0.786 | 44.3% | 74.4% (39) |
| US CPI YoY | 6 | 2022-07 to 2025-10 | 39 | LightGBM | 0.919 | 1.441 | +0.713 | 1.031 | 10.8% | 84.6% (39) |
| India CPI YoY | 1 | 2024-01 to 2026-10 | 34 | Elastic Net | 0.714 | 0.878 | +0.220 | 0.927 | 23.0% | 55.9% (34) |
| India CPI YoY | 3 | 2024-01 to 2026-08 | 32 | Elastic Net | 1.172 | 1.367 | +0.411 | 1.482 | 21.0% | 53.1% (32) |
| India CPI YoY | 6 | 2024-01 to 2026-05 | 29 | Mean | 1.809 | 2.240 | +1.464 | 2.012 | 10.1% | 69.0% (29) |
| US IP YoY | 1 | 2022-07 to 2026-10 | 52 | Elastic Net | 0.478 | 0.607 | +0.027 | 0.716 | 33.2% | 75.0% (52) |
| US IP YoY | 3 | 2022-07 to 2026-08 | 50 | Elastic Net | 0.598 | 0.753 | +0.026 | 0.912 | 34.5% | 76.0% (50) |
| US IP YoY | 6 | 2022-07 to 2026-05 | 47 | Elastic Net | 0.675 | 0.800 | -0.004 | 0.902 | 25.2% | 74.5% (47) |
| US unemployment | 1 | 2022-07 to 2025-10 | 39 | Elastic Net | 0.149 | 0.186 | +0.132 | 0.100 | -49.4% | 67.9% (28) |
| US unemployment | 3 | 2022-07 to 2025-10 | 39 | LightGBM | 0.373 | 0.432 | +0.372 | 0.115 | -222.9% | 75.9% (29) |
| US unemployment | 6 | 2022-07 to 2025-10 | 39 | LightGBM | 0.400 | 0.491 | +0.357 | 0.172 | -133.0% | 78.1% (32) |

Bias is forecast minus actual. Skill is one minus the ratio of model MAE to persistence MAE. Direction scores changes relative to the last known target, excluding flat actual or predicted changes. For the complete ladder, including simple exponential smoothing, see [all validation and test scores](09_forecast_models.csv).

## Fixed calibration error bands

The radius uses the absolute held-out error at rank ceil((n+1) × coverage) separately for every selected model and horizon. Require 19 calibration errors at 80% and 39 at 95% to avoid relying on a single maximum. India has 24 errors, so 95% is withheld. Widths respect the physical lower bound on growth and the 0–100 unemployment range. These are exploratory historical bands with dependent errors.

| Target | h | Calibration n | 80% coverage | Width | 95% coverage | Width |
|---|---:|---:|---:|---:|---:|---:|
| US CPI YoY | 1 | 42 | 89.7% | 1.775 | 100.0% | 4.178 |
| US CPI YoY | 3 | 42 | 100.0% | 4.330 | 100.0% | 6.058 |
| US CPI YoY | 6 | 42 | 94.9% | 6.669 | 97.4% | 7.423 |
| India CPI YoY | 1 | 24 | 82.4% | 2.121 | — | — |
| India CPI YoY | 3 | 24 | 78.1% | 3.590 | — | — |
| India CPI YoY | 6 | 24 | 69.0% | 4.131 | — | — |
| US IP YoY | 1 | 42 | 100.0% | 5.976 | 100.0% | 21.440 |
| US IP YoY | 3 | 42 | 100.0% | 8.964 | 100.0% | 33.747 |
| US IP YoY | 6 | 42 | 100.0% | 12.401 | 100.0% | 35.014 |
| US unemployment | 1 | 42 | 100.0% | 1.923 | 100.0% | 12.647 |
| US unemployment | 3 | 42 | 100.0% | 7.699 | 100.0% | 13.961 |
| US unemployment | 6 | 42 | 100.0% | 9.181 | 100.0% | 14.053 |

US calibration includes the exceptional 2020–21 movements. Very wide IP and unemployment ranges cover the test at the cost of low precision. India’s six-month CPI band undercovers. Treat both extremes as warnings about transport across economic periods.

## Stability by target year

Entries show selected MAE / persistence MAE in pp, with n in parentheses. Calendar years at the edges are incomplete. Comparisons across years can involve different target months.

| Target | h | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|
| US CPI YoY | 1 | 0.63 / 0.80 (5) | 0.61 / 0.81 (12) | 0.22 / 0.28 (12) | 0.27 / 0.30 (10) | — |
| US CPI YoY | 3 | 0.82 / 1.51 (3) | 0.49 / 1.39 (12) | 0.43 / 0.38 (12) | 0.26 / 0.40 (11) | 0.69 / 0.63 (1) |
| US CPI YoY | 6 | — | 2.37 / 2.68 (12) | 0.33 / 0.37 (12) | 0.14 / 0.17 (11) | 0.45 / 0.43 (4) |
| India CPI YoY | 1 | — | — | 0.57 / 0.87 (11) | 1.11 / 0.94 (12) | 0.43 / 0.96 (11) |
| India CPI YoY | 3 | — | — | 0.63 / 0.95 (9) | 1.96 / 1.61 (12) | 0.76 / 1.77 (11) |
| India CPI YoY | 6 | — | — | 0.80 / 1.02 (6) | 2.92 / 2.16 (12) | 1.15 / 2.40 (11) |
| US IP YoY | 1 | 0.45 / 1.21 (5) | 0.45 / 0.53 (12) | 0.65 / 0.88 (12) | 0.44 / 0.73 (12) | 0.36 / 0.50 (11) |
| US IP YoY | 3 | 0.67 / 1.08 (3) | 0.46 / 0.84 (12) | 0.76 / 0.96 (12) | 0.55 / 0.96 (12) | 0.61 / 0.83 (11) |
| US IP YoY | 6 | — | 0.49 / 1.14 (12) | 0.68 / 0.86 (12) | 0.69 / 0.79 (12) | 0.86 / 0.80 (11) |
| US unemployment | 1 | 0.26 / 0.04 (5) | 0.18 / 0.12 (12) | 0.12 / 0.10 (12) | 0.10 / 0.11 (10) | — |
| US unemployment | 3 | 0.25 / 0.07 (3) | 0.55 / 0.11 (12) | 0.38 / 0.13 (12) | 0.20 / 0.12 (11) | 0.32 / 0.10 (1) |
| US unemployment | 6 | — | 0.64 / 0.13 (12) | 0.42 / 0.26 (12) | 0.17 / 0.15 (11) | 0.26 / 0.10 (4) |

## Development diagnostics and scope

These are descriptive checks on the first validation training prefix. Lag correlations compare exact calendar pairs. Mean shift is the second-half mean minus the first-half mean in percentage points. Persistence and level shifts motivate a direct change model. No stationarity claim follows from these checks.

| Target | Lag 1 | Lag 12 | Half mean shift | SD |
|---|---:|---:|---:|---:|
| US CPI YoY | 0.925 | -0.216 | -0.768 | 1.297 |
| India CPI YoY | 0.909 | -0.053 | -1.911 | 1.579 |
| US IP YoY | 0.974 | -0.012 | -1.057 | 4.511 |
| US unemployment | 0.996 | 0.773 | 2.616 | 1.807 |

Selection minimizes validation MAE with a 3% tolerance favoring simpler methods. The US uses a small single-threaded LightGBM challenger. India lacks 140 direct training pairs at the first selection origin and uses the smaller ladder. No future exogenous values, projections or imputed targets enter any fold.

India IIP has only 31 usable growth observations. India unemployment and the remaining economies lack approved monthly targets. The readiness matrix has a US current-quarter nowcast gate only. A next-quarter GDP forecast remains disabled until independently screened.

Version `monthly-direct-v1` · [Specification](../config/monthly_forecast.yaml) · [Methods and commands](../docs/MONTHLY_FORECASTS.md) · [Readiness](07_data_coverage_decision.md)

Study snapshots 6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd. Each study ID resolves to its training, calibration and evaluation metadata in the private local store.
