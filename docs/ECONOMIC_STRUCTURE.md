# Economic states and changes in historical series

[Results](../reports/10_regimes_and_breaks.md) · [Settings](../config/structure.yaml) · [Coverage decision](../reports/07_data_coverage_decision.md)

## Run locally

Use the existing Windows environment from the repository root. After a dependency change run `.\scripts\setup.ps1`. The studies read the private warehouse and reviewed India supplement offline.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.models.structure
& $python -m meridian.models.structure --only regimes --as-of 2026-12-27
& $python -m meridian.models.structure --only breaks
& $python -m unittest discover -s tests -p test_structure.py
```

Only the default full run replaces the Markdown and CSV reports. The command prints the path of a content-addressed JSON file in `data/models/structure/`. Identical content reuses a verified file. The bundle contains library versions, typed results, input snapshot and supplement digests, methodology version, parameters and cutoff. No training or provider access occurs at import.

```python
from meridian.models.evidence import Evidence
from meridian.models import regimes, breaks

evidence = Evidence(as_of="2026-12-27")
result = regimes.analyze(evidence, country="USA")
print(result.current.rule, result.current.start, result.current.known_from)
print(result.counts, result.stability)
india = breaks.analyze("ind_cpi", evidence)
print(india.methodology)
print([(b.period, b.sensitivity) for s in india.segments for b in s.candidates if b.primary])
```

## Shared evidence

The approved IDs are `usa_gdp`, `usa_cpi` and `ind_cpi`. Read-only `Research.series` selects complete observations visible by the inclusive cutoff. The adapter verifies provider ID, frequency, adjustment, base, eligibility and exact IDs of both parents of each registered YoY. It checks the value against `100 × (current / year_earlier − 1)`. It rejects incompatible definitions, incomplete slices and unapproved records. The inputs exclude forecasts, estimates and imputation.

The strict filter uses actual local receipt evidence. All three selected histories became available locally on December 27, 2026. Earlier strict requests without verified inputs fail closed. A series' economic period does not determine its release date. A different study would be needed to use the short ALFRED windows for a verified historical evaluation.

## Quarterly regimes

- Use US calendar-quarter real GDP growth and the YoY change of the headline CPI index in March, June, September or December. The quarterly SAAR level ratio is simple year-on-year growth. Rates, credit and additional proxies were omitted to keep both axes economically identifiable.
- Change in a trailing w-quarter average equals `(x[t] − x[t−w]) / w`. Require all w+1 inputs even though the interior terms cancel. The default w is two. Positive GDP momentum indicates strengthening activity. Positive inflation momentum indicates rising inflation. A value within ±0.10 percentage points on either axis yields `near_threshold` to avoid forcing small changes into quadrants. Missing input means no label.
- `history` carries raw features, changes, exact parent IDs, missing references, phase, economic dates, earliest local availability and a separate hypothetical `pseudo_day` at the following month-end. The historical forward exercise assumes that lag and uses latest revisions. It never assigns the released GDP value to months within the quarter. `current` describes the latest supported completed quarter only.
- The first 80 complete observations train the Gaussian mixtures. Refit clipping quantiles, StandardScaler and covariance parameters inside each training prefix. Use 1–4 components, diagonal covariance, a 0.01 regularizer, four initializations per seed and three seeds. Compare BIC on the same transformed training set. Screen convergence, minimum assigned share, and the lowest pairwise adjusted Rand index across seeds. Apply the BIC improvement gate against one component. The no-state fallback retains the economic rules alone.
- For supported components, `probabilities` follows component order. Report inverse-scaled centroids and map unique quadrants only outside the threshold band. Compare expanding fits on common history with label-invariant ARI. Match refitted centroids by least total Euclidean distance in original percentage points for forward assignments. When no mixture qualifies, retain diagnostic counts and centroids of the best rejected multi-component alternative separately. It has no published assignments or probabilities. No latent-state smoothing or recession-risk interpretation is used.
- `10_regime_intervals.csv` contains inclusive economic dates, with gaps splitting runs. `10_regime_transitions.csv` contains nonzero counts and row-normalized probabilities including self-transitions. A state with no observed outgoing pair has no estimated transition row. Interpret them as sample descriptions only. The JSON preserves unclassified warm-up rows and missing-input flags.

## Offline breaks

Use `breaks.analyze(target, evidence)` to inspect all runs, including short exclusions. A missing calendar slot begins a new run. India’s documented basket change is an independent metadata marker. Twelve YoY values use a new numerator and an earlier basket in the denominator. Exclude those changes even though an official headline link permits headline growth analysis elsewhere.

The first channel fits piecewise constant YoY means. The second fits means of absolute consecutive changes to screen for changes in variability. Signed-step SD and level SD provide separate dispersion checks. A larger absolute step can reflect drift, so even a corroborated boundary is only a candidate. Each standardized signal uses Ruptures PELT with squared-error cost, all candidate offsets and an explicit minimum segment length. A constant series has no boundary. Statsmodels lag-one autocorrelation describes persistence. Penalties are sensitivity settings, without significance claims.

`10_break_records.csv` stores one record per channel, penalty and candidate boundary. Filter `primary=True` for the central penalty. The first period of the new segment is the reported boundary. Difference channels use the period ending the first new step. Summaries for neighboring difference segments share one level. Methodology records carry a separate method and documentation. An absent candidate is distinct from an excluded segment, recorded in the JSON. The rolling comparison uses two adjacent full windows. Its `window_end` is the last economic period needed for the contrast. Offline PELT can use the entire remaining sample. Neither result has a historical issuance time. No prospective alert is generated.
