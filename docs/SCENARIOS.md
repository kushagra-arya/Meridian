# Conditional economic scenarios

**For descriptive research only.** The fitted relationships are weak and change over time. The model does not identify the effects of a policy decision. In particular, the fitted payroll slope is negative after controlling for prior GDP, and the funds slope changes sign with lag choice. Avoid using either as a causal multiplier.

[Findings](../reports/12_scenario_modelling.md) · [Examples](../config/scenario_examples.json) · [Input schema](scenario_spec.schema.json) · [Result schema](scenario_result.schema.json) · [Configuration](../config/scenarios.yaml)

## Run locally

Use the repository root, existing Python 3.12 environment and approved private snapshot. The engine makes no requests. All CLI commands read the reviewed data and check eligibility.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.models.scenarios status
& $python -m meridian.models.scenarios evaluate
& $python -m meridian.models.scenarios run --example funds_once
$result = & $python -m meridian.models.scenarios run --example funds_held --export | ConvertFrom-Json
$folder = Join-Path data/models/scenarios/exports $result.run_id
& $python -m meridian.models.scenarios run --spec (Join-Path $folder input.json)
& $python -m unittest discover -s tests -p test_scenarios.py
```

`evaluate` writes the report, per-cutoff diagnostics, example paths and JSON schemas. `run` accepts one example or one local JSON object up to 8 KiB. `--export` writes the validated input, complete output and a CSV of the trajectories to the run directory above. Cached inputs and output receipts live separately in `data/models/scenarios/inputs` and `outputs`. All are ignored by Git. The run ID binds the scenario specification to the estimated model, data and cutoff. Repeating a run checks the content and preserves its first processing timestamp.

```python
from meridian.models.scenarios import Engine, Spec

engine = Engine()
spec = Spec(name="custom", economy="USA", horizon=4, variable="funds",
            unit="bp", kind="path", implementation="2027-03-31",
            values=(25, 50, 25))
result = engine.run(spec)
for row in result.steps:
    print(row.quarter, row.baseline.point, row.scenario.point, row.delta_pp.point)
```

## What the input means

US GDP is measured in real YoY percent on US calendar quarters. The two exposures are the closing month's seasonally adjusted payroll YoY growth rate and unadjusted monthly average effective federal funds rate. The available shocks are **absolute differences from that exposure's flat baseline**, never compounded changes. Only one variable can change per run. The other remains fixed. Simultaneous shocks, annual interpolation, alternative countries and arbitrary coefficients are unsupported.

| Field | Meaning |
|---|---|
| `implementation` | Calendar quarter-end date naming the exposure's reference month. A March 31 implementation changes March's conditional observation. The first possible GDP difference is Q2. There is no intraday implementation or day-count conversion. |
| `horizon` | One to four GDP quarters after the common bridge quarter. The implementation date must correspond to one of those quarters' preceding closes and follow the cutoff. |
| `variable` | `funds` for the effective rate, `payroll` for payroll growth. Neither corresponds to a shock in employment counts or a central bank target range. |
| `unit` | `pp` for percentage points. Funds also accepts `bp` with 100 basis points per percentage point. |
| `impulse` | One deviation in the specified closing month, then return to baseline. GDP can retain the difference through its own lag. |
| `sustained` | One fixed deviation at every remaining close starting at implementation. No extra increments. |
| `path` | Supply one deviation per remaining close, including implementation. Earlier dates remain unchanged. |

The December 2026 close is still unknown at the reviewed cutoff. A value specified there is a hypothetical whole-month average or growth reading, not a promise that an action on the final day can attain it. For assumptions entirely in future months, start at March 31, 2027 or later.

`status` reports allowed pp deviations. Each limit is the intersection of the observed 2.5th–97.5th percentile range for quarter-to-quarter exposure changes, level support relative to the anchor, and explicit absolute caps of 1 pp for funds and 1.5 pp for payroll. These conservative caps reduce exposure to extreme tails. Actual transitions and reversals must also lie within observed step extrema. A path outside the central 90% of observed levels raises a warning. These are empirical guardrails and cannot establish the feasibility of policy interventions. Unsupported scenarios fail before publication.

## Estimation and uncertainty

The data adapter verifies the snapshot, approved forecast-independent series IDs, units, scope, base, adjustment, exact month alignment, continuity and freshness. GDP and payroll use registered YoY changes. GDP's seasonally adjusted annual-rate levels cancel in the YoY ratio. Rates remain percentage levels. The engine requires 80 prior aligned training rows and 16 scored origins at each horizon. Full column rank, nonconstant predictors, variance inflation factors at most five, nonzero residual dispersion and an absolute fitted GDP coefficient below one are required. Failure returns an unavailable reason. India remains disabled even if a caller supplies an input vector.

For each historical origin, the dependent series is censored at the preceding quarter and exposures at the preceding month. The current GDP bridge uses lagged GDP growth and the previous quarter's closing exposures. From there, each step uses the preceding simulated growth and the specified exposure path. The second-lag sensitivity shifts both exposure terms by one more quarter. There is no endogenous response of payrolls or interest rates. The recent four quarters are complete under the stronger full-continuity check. All historical outcomes use the snapshot's revisions and assumed reporting delays. Some actual publication dates may have differed.

Fit by standardizing the regressors within the available training slice. The Ridge penalty is applied to the mean squared error objective. Back-transform to percent units before simulation. The covariance and signed relationships depend on omitted variables, autocorrelation and sample history. There is no instrument, orthogonalization or identified policy impulse.

Overlapping moving blocks preserve some dependence within the four-quarter blocks. Sample aligned training rows and refit scaling and slopes in each bootstrap draw. Independently resample centered training residuals in contiguous blocks. Each paired baseline and changed path shares its estimated coefficients and innovations. Report the central 80% and 95% empirical quantiles, including for the paired delta. The point is the original fitted conditional path with zero innovations. Ranges do not account for misspecified lags, exposure uncertainty, confounding or changing policy behavior. Zero deviations imply identical simulated trajectories including the uncertainty bounds.

The evaluation records forecast error on a flat-exposure path. Later outcomes enter only for scoring or after becoming eligible in a subsequent training window. Its short overlapping samples are descriptive diagnostics. The [holdout](../reports/12_scenario_holdout.csv) and [scenario paths](../reports/12_scenario_paths.csv) remain separate from official observations, the monthly forecast system and the GDP nowcast.
