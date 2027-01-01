# 08 · US GDP nowcast evaluation

**Research estimate for 2026 Q4 as of 2026-12-26 — 1.96% real GDP growth YoY.**
The last published quarter grew 2.28% YoY in that information set. The current target has no first print in the archive. This is a historical reconstruction using verified ALFRED inputs. Processing timestamps are stored separately.

**Decision.** Keep persistence beside the experimental Ridge bridge. Its holdout MAE skill against persistence was -26.5%, 3.3% and 3.8% in M1, M2 and M3. The sign and size of the advantage depend on the evaluation window. No method is promoted on these data.

## What was measured

- [Readiness](07_data_coverage_decision.md) approves US GDP with payrolls. [Catalogue](../config/series_catalog.yaml) target `fred.USA.real_gdp` maps to BEA GDPC1. Features and outcomes use the [ALFRED archive](07_us_vintage_origins.csv) and its [BEA first-release dates](../config/vintage_extension.yaml). The release and preceding date are checked in the provider records. The 2025 Q3 initial estimate appeared December 23.
- Each calendar quarter’s actual is 100 × (GDPC1 at t / GDPC1 at t−4 − 1) in the **same first-release vintage**. Billions of chained 2012 or 2017 dollars at SAAR depending on the vintage. The reference basis changed in 2023. Ratios stay within a basis. This is YoY growth, with no QoQ annualization.
- At each month-end, reconstruct the entire available training history back to 2003 from that exact cutoff. GDP history and payroll observations may include revisions already known then. No later snapshot, assumed publication lag, filled target or target-quarter GDP enters training. Training rows represent the history available to the forecaster at the origin. They are not separate first-print datasets for every pre-2022 quarter.
- GDP YoY lagged one quarter captures persistence. BLS PAYEMS is seasonally adjusted employment in thousands. Its YoY change captures recent labor demand. M1 uses the final payroll month before the quarter. M2 uses its first month and M3 its second. Each date and denominator must be present in the vintage. Even a newly observed later month cannot change this fixed mask. The quarter-to-date alternative averages available monthly payroll growth rates, never sums jobs. At M1 it uses the same prior-quarter anchor. At M2 it coincides with the primary input.
- An expanding fit uses complete prior quarters, with a minimum of 60 and four recent GDP/payroll alignments. A missing anchor or GDP lag forces abstention. Training counts after adding the GDP lag range from 71 to 89. The [timeline CSV](08_nowcast_timeline.csv) gives exact cutoffs, release distances, sample sizes, predictions and signed errors for all methods. No comparable panel of post-quarter, pre-release predictor dates was verified.
- Only GDPC1 and PAYEMS enter the approved specification. IP and sales remain outside this experiment. Optional DFM and GDPNow benchmarking are disabled. A two-signal panel offers little support for another latent factor, and there is no matched first-print YoY GDPNow archive here.

## Design and holdout

[Specification](../config/gdp_nowcast.yaml) `us-bridge-v1` was fixed before scoring. The first five quarters, 2022 Q1–2023 Q1, are development observations. The final 14 quarters, 2023 Q2–2026 Q3, are the untouched comparison period. There was no search over hyperparameters or predictors. Stage-specific models refit each origin. Past evaluation quarters may enter a later training window only after GDP is available. No random split or random solver is used.

Persistence copies lagged GDP YoY. Average uses the same training quarters as Ridge. The lag-only variant drops PAYEMS. The primary model standardizes two columns with training means and population SDs, then minimizes mean squared error plus 0.1 times the squared coefficient norm, with an unpenalized intercept. PCA Ridge keeps one training-only principal component of that same standardized panel. With two columns the leading direction is proportional to (1, sign of the training correlation). The alternative QTD bridge changes only the monthly signal.

**39 test predictions across 14 distinct quarters.** MAE, RMSE and bias are percentage points. Error is estimate minus first print. Skill equals 1 − MAE / baseline MAE, so negative values mean worse accuracy. Sign accuracy compares nonzero YoY signs. All 14 holdout quarters had positive growth. Even an always-positive rule would score 100%. Repeated stages and overlapping four-quarter changes are dependent.

| Stage | Method | n | MAE | RMSE | Bias | Sign | Skill vs persist | Skill vs mean |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| M1 | persistence | 12 | 0.325 | 0.414 | -0.014 | 100.0% | 0.0% | 36.6% |
| M1 | average | 12 | 0.512 | 0.640 | -0.436 | 100.0% | -57.8% | 0.0% |
| M1 | lag_ridge | 12 | 0.350 | 0.434 | -0.226 | 100.0% | -7.8% | 31.7% |
| M1 | ridge | 12 | 0.411 | 0.526 | -0.263 | 100.0% | -26.5% | 19.9% |
| M1 | pca_ridge | 12 | 0.287 | 0.352 | -0.205 | 100.0% | 11.6% | 44.0% |
| M1 | qtd_ridge | 12 | 0.411 | 0.526 | -0.263 | 100.0% | -26.5% | 19.9% |
| M2 | persistence | 13 | 0.327 | 0.405 | -0.048 | 100.0% | 0.0% | 36.0% |
| M2 | average | 13 | 0.510 | 0.630 | -0.440 | 100.0% | -56.2% | 0.0% |
| M2 | lag_ridge | 13 | 0.355 | 0.437 | -0.246 | 100.0% | -8.6% | 30.5% |
| M2 | ridge | 13 | 0.316 | 0.370 | -0.191 | 100.0% | 3.3% | 38.1% |
| M2 | pca_ridge | 13 | 0.261 | 0.324 | -0.175 | 100.0% | 20.2% | 48.9% |
| M2 | qtd_ridge | 13 | 0.316 | 0.370 | -0.191 | 100.0% | 3.3% | 38.1% |
| M3 | persistence | 14 | 0.331 | 0.399 | -0.034 | 100.0% | 0.0% | 29.3% |
| M3 | average | 14 | 0.468 | 0.594 | -0.400 | 100.0% | -41.5% | 0.0% |
| M3 | lag_ridge | 14 | 0.337 | 0.422 | -0.219 | 100.0% | -1.8% | 28.1% |
| M3 | ridge | 14 | 0.318 | 0.389 | -0.189 | 100.0% | 3.8% | 32.0% |
| M3 | pca_ridge | 14 | 0.250 | 0.333 | -0.165 | 100.0% | 24.5% | 46.7% |
| M3 | qtd_ridge | 14 | 0.313 | 0.379 | -0.188 | 100.0% | 5.5% | 33.2% |

PCA had the smallest holdout MAE at every stage. Its development errors were larger than lag-only Ridge at each stage. Choosing it now would reuse the test set. The primary model’s late-stage gains on the holdout reverse when earlier quarters enter the comparison. A later independent evaluation is needed before changing the specification.

### Development and full-window sensitivity

| Stage | Sample | n | Persistence MAE | Mean MAE | Lag Ridge MAE | Ridge MAE | PCA Ridge MAE | QTD Ridge MAE |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| M1 | Development | 5 | 1.098 | 0.699 | 0.502 | 0.506 | 1.035 | 0.506 |
| M1 | All | 17 | 0.552 | 0.567 | 0.395 | 0.439 | 0.507 | 0.439 |
| M2 | Development | 5 | 1.108 | 0.699 | 0.511 | 2.011 | 1.436 | 2.011 |
| M2 | All | 18 | 0.544 | 0.563 | 0.398 | 0.787 | 0.587 | 0.787 |
| M3 | Development | 5 | 1.112 | 0.710 | 0.532 | 2.065 | 1.451 | 2.032 |
| M3 | All | 19 | 0.537 | 0.532 | 0.388 | 0.778 | 0.566 | 0.765 |

## Interval diagnostics

For each primary prediction use only prior, same-stage absolute first-print errors released by the cutoff, including development errors. Radius is the sorted error at ceil((n+1) × nominal coverage), counting from one. Require nine residuals for 80% and nineteen for 95%. The 80% rule leaves at least two upper ranks including the selected rank. The first 95% radius uses the maximum. This expanding historical calibration has small, dependent samples and changing error distributions. It offers no guaranteed coverage.

| Stage | Nominal | Issued / test | Observed coverage | Mean width, pp |
|---|---:|---:|---:|---:|
| M1 | 80% | 8/12 | 100.0% | 1.667 |
| M1 | 95% | 0/12 | — | — |
| M2 | 80% | 9/13 | 100.0% | 4.702 |
| M2 | 95% | 0/13 | — | — |
| M3 | 80% | 10/14 | 100.0% | 4.668 |
| M3 | 95% | 0/14 | — | — |

Wide bands cover all scored 80% cases. This small sample gives little evidence of nominal calibration. No 95% interval had enough earlier errors to be tested. The December 95% range is an unvalidated sensitivity range.

## Q4 nowcast history

The longer verified panel ends September 30. Q4 uses its frozen training history through 2026 Q2, with 89 complete prior quarters per stage, and the shorter canonical GDPC1 and PAYEMS snapshots for updated inputs. The training and current US GDP levels use the same chained 2017 basis. This frozen-fit mode differs from expanding-window evaluation. December 26 also precedes month-end. The verified availability date limits the estimate.

| Cutoff | Stage | GDP lag YoY | Payroll month | Payroll YoY | Ridge YoY | Errors | 80% range | 95% range |
|---|---|---:|---|---:|---:|---:|---|---|
| 2026-10-31 | M1 | 2.066 | 2026-09 | 0.313 | 2.175 | 17 | [1.35, 3.00] | abstain |
| 2026-11-30 | M2 | 2.290 | 2026-10 | 0.559 | 2.022 | 18 | [-0.14, 4.18] | abstain |
| 2026-12-26 | M3 | 2.283 | 2026-11 | 0.480 | 1.962 | 19 | [0.52, 3.40] | [-0.99, 4.92] |

The latest estimate changed -0.060 pp from the preceding run. The mapping changed from M2 to M3 as the GDP vintage and payroll reference month changed. The intercept contributed a change of +0.000 pp. Changes in fitted GDP and payroll terms were -0.003 and -0.057 pp. These are model associations.

Latest intercept 2.1912%. Each standardized coefficient below is the fitted change in percentage points per training SD.

| Feature | Value | Z | Coefficient | Contribution, pp |
|---|---:|---:|---:|---:|
| gdp_yoy | 2.2826 | 0.0308 | 0.2868 | +0.0088 |
| payroll_yoy | 0.4796 | -0.1649 | 1.4426 | -0.2379 |

## Exclusions

- 2025-10-31 — PAYEMS YoY absent for 2025-09-01, GDP YoY absent for 2025-07-01.
- 2025-11-30 — PAYEMS YoY absent for 2025-10-01, GDP YoY absent for 2025-07-01.
- 2026-01-31 — GDP YoY absent for 2025-10-01.

India remains **unavailable**. MoSPI’s fiscal year starts in April. Constant 2022–23 INR crore GDP has 18 quarterly levels and 14 valid YoY changes. Seasonal adjustment is unconfirmed. Total IIP and GDP overlap for only 9 / 10 / 10 quarters by stage before timing checks. The minimum is 60 training quarters plus 12 holdouts. These local first-seen levels do not establish historical release chronology. No India model or pseudo-real-time score was produced.

## Primary error timeline

Each stage cell is the estimate followed by its signed error in parentheses. All entries use percent YoY or percentage-point errors. A dash means an ineligible date.

| Target | Split | First release | Actual | M1 | M2 | M3 |
|---|---|---|---:|---:|---:|---:|
| 2022 Q1 | development | 2022-04-28 | 3.57 | 3.68 (+0.11) | 4.64 (+1.07) | 4.83 (+1.26) |
| 2022 Q2 | development | 2022-07-28 | 1.62 | 2.46 (+0.84) | 4.40 (+2.78) | 4.57 (+2.96) |
| 2022 Q3 | development | 2022-10-27 | 1.77 | 1.21 (-0.56) | 3.94 (+2.16) | 3.94 (+2.17) |
| 2022 Q4 | development | 2023-01-26 | 0.96 | 1.37 (+0.41) | 3.46 (+2.50) | 3.46 (+2.50) |
| 2023 Q1 | development | 2023-04-27 | 1.56 | 0.96 (-0.60) | 3.11 (+1.54) | 3.00 (+1.44) |
| 2023 Q2 | holdout | 2023-07-27 | 2.56 | 1.42 (-1.13) | 2.79 (+0.24) | 2.94 (+0.39) |
| 2023 Q3 | holdout | 2023-10-26 | 2.93 | 2.11 (-0.82) | 2.67 (-0.26) | 2.65 (-0.28) |
| 2023 Q4 | holdout | 2024-01-25 | 3.11 | 2.44 (-0.66) | 2.64 (-0.47) | 2.61 (-0.49) |
| 2024 Q1 | holdout | 2024-04-25 | 2.97 | 2.60 (-0.37) | 2.66 (-0.31) | 2.63 (-0.34) |
| 2024 Q2 | holdout | 2024-07-25 | 3.12 | 2.50 (-0.62) | 2.59 (-0.53) | 2.60 (-0.52) |
| 2024 Q3 | holdout | 2024-10-30 | 2.66 | 2.63 (-0.02) | 2.55 (-0.11) | 2.54 (-0.12) |
| 2024 Q4 | holdout | 2025-01-30 | 2.48 | 2.39 (-0.10) | 2.42 (-0.06) | 2.48 (-0.01) |
| 2025 Q1 | holdout | 2025-04-30 | 2.05 | 2.29 (+0.24) | 2.36 (+0.31) | 2.35 (+0.30) |
| 2025 Q2 | holdout | 2025-07-30 | 1.99 | 2.04 (+0.06) | 2.25 (+0.26) | 2.21 (+0.22) |
| 2025 Q3 | holdout | 2025-12-23 | 2.33 | 2.01 (-0.32) | 2.14 (-0.19) | 2.13 (-0.20) |
| 2025 Q4 | holdout | 2026-02-20 | 2.23 | — | — | 1.98 (-0.25) |
| 2026 Q1 | holdout | 2026-04-30 | 2.66 | — | 1.82 (-0.84) | 1.69 (-0.97) |
| 2026 Q2 | holdout | 2026-07-30 | 2.10 | 2.56 (+0.46) | 1.84 (-0.26) | 1.90 (-0.20) |
| 2026 Q3 | holdout | 2026-10-29 | 2.07 | 2.19 (+0.12) | 1.80 (-0.27) | 1.90 (-0.17) |

## Reproduce

Run `python -m meridian.models.nowcast backtest` and `python -m unittest discover -s tests` from the repository root with the local archive. [Commands and storage contract](../docs/GDP_NOWCAST.md).

- Warehouse snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`
- ALFRED supplement manifest `f74e0aa4a4390f534ae0a23118cec5be5c0b1cdafcaeb4ef5eaca67f2fed15f7`
- Evaluation `90e6af68721f2c885d470b6cbad5b5f485bf9d8be9f5b93aa10fc5c12ab5014d`
- Latest run `075f9989a9342a7a60d5643428b0b5330a569c90719e28ff4773b0c9d2d0d7a5`
- Latest fitted artifact `f65840c286ebcb7b45e60b14d9bf2ccb56ecebf229169107651c0b71a64caba1`

The raw vintage archive, model parameters, dated run receipts and scored records stay under ignored local data paths. No external uploads.
