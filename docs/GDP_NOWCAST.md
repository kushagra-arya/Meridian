# Quarterly GDP nowcasting

[Evaluation and estimates](../reports/08_nowcast_evaluation.md) · [Origin-level evidence](../reports/08_nowcast_timeline.csv) · [Frozen specification](../config/gdp_nowcast.yaml) · [Typed contracts](../src/meridian/models/nowcast/contracts.py)

## Local use

Run from the repository root with the native Python 3.12 environment. The snapshot, approved readiness report, private ALFRED supplement and BEA date map are required. All commands are offline. No new dependencies are needed.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.models.nowcast backtest
& $python -m meridian.models.nowcast train USA 2026-10-01 --as-of 2026-12-26
& $python -m meridian.models.nowcast infer USA 2026-10-01 --as-of 2026-12-26 --version us-bridge-v1
$runs = & $python -m meridian.models.nowcast timeline USA 2026-10-01 | ConvertFrom-Json
& $python -m meridian.models.nowcast compare $runs[-2].run_id $runs[-1].run_id
& $python -m unittest discover -s tests -p test_nowcast.py
```

```python
from meridian.models.nowcast import Engine, change_between

engine = Engine()
nov = engine.infer("USA", "2026-10-01", "2026-11-30")
dec = engine.infer("USA", "2026-10-01", "2026-12-26", "us-bridge-v1")
print(dec.point, dec.training_end, dec.features.payroll_mask)
print(dec.intervals, dec.evaluated_metrics)
print(change_between(nov, dec))
```

The single-call interface is `nowcast(economy, target_quarter, cutoff, model_version)`. Pass an ISO calendar quarter start and a date-only inclusive ALFRED information day. An intraday string is invalid. Unsupported dates, unavailable signals, released targets or an unsupported country/version raise `Unavailable`. Invalid ISO or input-integrity failures raise `ValueError`. The CLI exits nonzero. The version declares a target and specification. Artifact IDs distinguish each fit.

## Reading a result

- `point` is first-estimate US real GDP YoY in percent. The archive has no Q4 actual. Input availability is recorded separately from the UTC processing timestamp. Historical runs are reconstructed at the stated cutoffs.
- `features` includes the lagged GDP period, payroll reference month, three availability flags in quarter order and the mean of eligible current-quarter payroll YoY readings. An empty first-month mask is expected. M1 uses the prior quarter's final payroll month. No hidden imputation or estimation of absent GDP occurs.
- `sources` identifies the exact information days, payload hashes, units, bases and known provider vintage dates. The exact historical panels retain their selected ALFRED day where the last underlying revision date is unknown. The release-day score may live in a multi-date response with the preceding-day observation.
- `intervals` carries bounds, number of prior first-print errors and reliability warnings. Null bounds mean abstention. `evaluated_metrics` covers earlier released holdout outcomes for that stage only. Scores for the target itself are kept separately. Skill is a fraction in the API and displayed as a percentage in the report.
- `influences` plus the intercept reconstruct the point. Differences between stages include changes in coefficients, intercepts, scaling and information. They cannot isolate a causal effect of a data release.

## Reproduction and updates

The panel verifies the [coverage decision](../reports/07_data_coverage_decision.md), current warehouse identity, supplemental receipts and [release map](../config/vintage_extension.yaml). Each historical fit uses an expanding sample of previously published quarters in the origin’s vintage. Historical training labels may have been revised by that origin. The evaluation compares the held-out quarter only with its confirmed first print. Window-specific training ends vary with the real GDP release schedule. The two-column standardized Ridge and PCA solutions use deterministic closed forms. No stochastic seed or hyperparameter search is involved.

`backtest` writes the report and CSV, scores the approved 57 historical cutoffs including explicit exclusions, and records the three separately supported Q4 dates. `train` persists or verifies the primary fit. `infer` reconstructs any missing prior error history, then reuses the exact stored run when possible. Checksums are verified on reads. Individual artifacts, scored outcomes and run receipts are immutable under `data/models/nowcast/{artifacts,scores,runs,evaluations}/`. That folder is local and ignored by Git. Report files are regenerable.

There is no scheduler in this module. A repeated check at an unchanged approved cutoff reuses the same receipt and timestamp. Future releases require approved exact GDPC1 and PAYEMS cuts, compatible metadata, the updated readiness evidence and a new configured check date. A new forecast quarter also needs a supported training panel and verified target status. Do not advance the date of an old information set to simulate a fresh run. Historical evaluation dates require a confirmed first-print map and prior-day absence check. Keep old versions for audit and require another independent test window before replacing the primary method.

India remains gated by the actual GDP/IIP overlap and lack of release history. GDPNow benchmarking, a dynamic factor model, a post-quarter stage and automatic source collection remain outside this build.
