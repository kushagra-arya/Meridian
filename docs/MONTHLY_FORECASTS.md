# Monthly forecasts

[Evaluation](../reports/09_forecast_evaluation.md) · [Research outlook](../reports/09_forecast_outlook.md) · [Settings](../config/monthly_forecast.yaml) · [Readiness](../reports/07_data_coverage_decision.md) · [Python types](../src/meridian/models/forecast/contracts.py)

## Reproduce locally

Use the repository root and the reviewed private warehouse and MoSPI supplement. The Windows setup installs the pinned CPU packages in Python 3.12.10. Run setup once after updating dependencies. Forecast commands are offline.

```powershell
.\scripts\setup.ps1
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.models.forecast backtest
& $python -m meridian.models.forecast train
& $python -m meridian.models.forecast forecast
& $python -m meridian.models.forecast inspect --target ind_cpi
& $python -m meridian.models.forecast backtest --changed-only
& $python -m meridian.models.forecast train --target usa_ip --changed-only
& $python -m meridian.models.forecast forecast --target ind_cpi --horizon 6 --changed-only
& $python -m unittest discover -s tests -p test_forecast.py
```

Use `inspect --kind studies --id HASH`, `--kind fits` or `--kind issues` with the exact digest printed by the CLI. Full backtest regenerates the evaluation, model scores and origin CSV. Full forecast regenerates the research outlook. Filtered and changed-only commands never replace the full reports. The same module commands work with an activated Python environment.

```python
from meridian.models.forecast import Engine

engine = Engine()
study = engine.backtest("ind_cpi", 6)
print(study.champion, study.results[study.champion])
sequence = engine.forecast("ind_cpi", (1, 3, 6))
for issue in sequence.forecasts:
    print(issue.target, issue.point, issue.range80, issue.range95)
print(engine.forecast("usa_cpi").withheld)
```

## Eligibility and timing

The engine verifies the [reviewed matrix](../reports/07_data_coverage_decision.json), snapshot ID, provider codes, units, base, adjustment, approved horizons, counts and recent-history policy. It reconciles each positive-level YoY calculation to the registered analysis series. Target observations must be published or source-latest in the archive. Explicit gaps and partial periods cannot enter a feature or label. Neither provider estimates nor institutional forecasts are forecast inputs.

| Name | Target | Source | Monthly convention |
|---|---|---|---|
| `usa_cpi` | Headline inflation, YoY % | FRED / BLS CPIAUCNS | NSA, 1982–84 index |
| `ind_cpi` | All India Combined headline inflation, YoY % | MoSPI official linked 2024 headline | Adjustment unknown. Back series through December 2024. Current basket from January 2025 |
| `usa_ip` | Industrial production growth, YoY % | FRED / Federal Reserve INDPRO | SA, 2022 index |
| `usa_unemployment` | Civilian unemployment rate, % of labor force | FRED / BLS UNRATE | SA level |

All four support direct 1, 3 and 6 month studies under `READY_PSEUDO_REALTIME`. This archive establishes local first sight on December 27, 2026. Earlier origins are hypothetical historical experiments on today's archived revisions. They cannot verify unrevised publication-time forecasting performance. Only the original headline link is authorized across India's basket change. The result does not extend to components.

For origin month o, forecast target month t = o + h. The information set is capped at o−1. For example, December 2026 uses at most November observations to predict January, March and June 2027. Historical cutoffs are month-ends. Current issues carry the actual snapshot review date as cutoff and a separate UTC processing timestamp. These dates can precede the end of the information month. There is no automatic provider collection or scheduled job here.

A training example at historical origin u can enter the fit only if u+h ≤ o−1. Any missing target, missing recent window, missing seasonal comparator or missing index denominator excludes that example. Scored tests require 120 previous CPI growth readings or 96 previous IP/rate readings, 12 consecutive recent months, and at least 24 test origins per horizon. A new issue also requires a fresh series and the same recent window. An absent current input appears in `Sequence.withheld`. Unapproved names and horizons raise `Disabled`.

## Predictors and selection

The two growth targets and inflation use `100 × (index[t] / index[t−12] − 1)` on the same definition. Unemployment remains in percent. No transformation converts changes in rates into percentage growth. The direct regressors predict the change from the last target, in percentage points, then add that anchor back.

The compact feature vector contains the latest target, one-month change, latest minus three-month mean, three-month minus twelve-month mean and last year's same target month minus latest. For indices, add `100 × (index[o−1] / index[t−12] − 1) − latest YoY`. This isolates a known base effect under a flat numerator. Both indices were available under the embargo because h ≤ 6. No future index, interest rate, commodity price or other exogenous realization enters the model.

Each origin expands the sample and refits all models. The ladder and tie order are persistence, historical mean, seasonal naive, ETS(A,N,N), Elastic Net and LightGBM. Seasonal naive uses the target's corresponding month one year earlier, even for adjusted series as a diagnostic comparator. Additive exponential smoothing picks its alpha by one-step training squared error on the fixed grid. An absent month makes no state update. Initial training diagnostics record lag-1 and lag-12 correlation, half-sample mean shift and sample history dispersion. These diagnostics do not select lags using the test sample.

Elastic Net fits training-only population scaling to complete predictor/response pairs. Its persisted slopes and intercept are converted to response units. The standardized penalty is 0.05 with equal L1 and L2 mixing. LightGBM requires at least 140 completed training pairs at the first validation origin. The US has 150–167, India has 42–47. To limit flexibility, use 24 rounds, at most three leaves, depth two and 30 examples per leaf, CPU only with one thread. No ensemble or random splits. Version `monthly-direct-v1` uses seed 807.

The validation winner has the lowest MAE subject to preferring a simpler earlier method within 3% of the minimum. This tolerance and all block dates were set before evaluation. Selection precedes calibration, which precedes testing. The India development folds are nested inside the initial 120-month history. The earliest development fit has 60 known target observations. No shortened development fold is counted as an outer test. Test observations can enter later expanding fits once their assumed reporting month has passed. Neither champion choice nor calibration radii change during the test. A validation winner that loses to persistence is flagged as experimental. The benchmark remains visible.

## Uncertainty and records

Use only the selected model's absolute errors on the separate calibration block, by target and horizon. For probability p, take the one-based rank `ceil((n+1) × p)`. Require 19 residuals for 80% and 39 for 95% so at least two ranks remain including the selected rank. Unsupported bounds are null. Intersect bands with the physical domain of the target in both evaluation and inference. Report empirical coverage, width and issue counts. Dependence, overlapping horizons, shifts in the economy and basket changes limit interpretation. Very wide intervals can have high measured coverage and little decision value.

MAE, RMSE and signed mean error use percentage points. Error equals estimate minus realization. Skill is `1 − MAE / MAE(persistence)`. Direction uses non-flat movements relative to the last observed value and returns the scored count. The yearly breakdown uses target year. Entire missing months remain absent. The timeline distinguishes `meridian_backtest` from `official_latest_revised`. The separate `meridian_forecast` issue omits any future actual. IMF outlooks stay in their existing external forecast representation.

Local JSON under `data/models/forecast/` is ignored by Git. `studies/` contains target registry, data fingerprints, split dates via fold records, training lengths, parameters, library versions, diagnostics, model selection, calibration and scores. `fits/` contains the chosen deployable research parameters or LightGBM text model. `issues/` contains immutable dated predictions referencing both IDs. All use schema validation, content checksums, writer locking and atomic publication. There is no pickle. A subsequent realization must be compared by target and month in a separate result without modifying the issue.

Keys include the target history and definition, horizon, settings, code and dependency versions. A forecast key also uses the cutoff and current features. Identical runs reuse prior timestamps. An updated warehouse must first be reviewed against the readiness decision. A changed target or implementation produces new IDs. An unrelated provider change can reuse the previous study and fit, retaining their original training snapshot. Run full commands to refresh the published tables from cached records.
