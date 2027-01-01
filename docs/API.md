# MERIDIAN local research API v1

[OpenAPI 3.1](openapi.json) · [Series catalogue](../config/series_catalog.yaml) · [Render deployment](RENDER.md)

Active country filters accept `USA` and `IND`. The registry, comparison defaults, quality summaries and CSV coverage export share this scope. Other country parameters produce HTTP 422. Direct lookups of retired series IDs return no data. Old audit reports, ingestion manifests and immutable warehouse snapshots keep their original scope for verification. The offline historical validation script explicitly opts into that archive.

## Start and verify

Use the repository root on native Windows, Python 3.12.10 and the existing private archive. The setup script installs the pinned FastAPI, Uvicorn and HTTPX dependencies. A source checkout alone does not contain the data or fitted models.

```powershell
.\scripts\setup.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -m meridian.service index
& $py -m meridian.service schema
& $py -m unittest discover -s tests -p test_service.py
& $py scripts/check_api.py
& $py -m meridian.service serve --port 8765
```

The smoke script binds a temporary Uvicorn listener on IPv4 loopback, verifies every declared operation over HTTP and closes it. The last command starts a separate single-worker listener until Ctrl+C. Use the commands below from another PowerShell session while it runs.

```powershell
$base = "http://127.0.0.1:8765"
$api = "$base/api/v1"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$api/observations?country=USA&series_id=alfred.USA.real_gdp&as_of=2026-10-29&start=2026-07-01"
Invoke-RestMethod "$api/observations?country=USA&series_id=fred.USA.cpi_headline&transformation=yoy&limit=4"
Invoke-RestMethod "$api/outlooks?country=IND&indicator=real_gdp_growth&start_year=2025&end_year=2027"
$models = (Invoke-RestMethod "$api/models?task=nowcast&stage=3").data
$left = ($models | Where-Object family -eq 'ridge').model_id
$right = ($models | Where-Object family -eq 'persistence').model_id
Invoke-RestMethod "$api/backtests/compare?left=$left&right=$right"
$spec = (Get-Content -Raw config/scenario_examples.json | ConvertFrom-Json)[2]
Invoke-RestMethod "$api/scenarios" -Method Post -ContentType 'application/json' -Body ($spec | ConvertTo-Json)
```

## HTTP contract

`GET /health` and `GET /openapi.json` are at the root. All resources in the tables below use `/api/v1`. Query names are case sensitive. Unknown keys, duplicate scalar parameters and unsupported values are rejected. Dates are ISO 8601. An observation identifies the inclusive economic period. A cutoff identifies the information set.

Responses use `schema_version`, `status`, `snapshot_id`, `data`, `warnings`, `total` and `next_offset`. Optional fields can be null. Decimal observations are strings to preserve precision. Fitted model outputs are numeric. Lists with `limit` and `offset` accept 1–200 and 0–100000 respectively, with defaults 50 and 0. Use the returned offset until null. Some inherently bounded summaries return a single object. API consumers should inspect both the envelope and per-item fields.

| State | Interpretation |
|---|---|
| `ready` | The requested record or calculation is available under its stated definition. |
| `partial` | Some cells, inputs, or methods are unavailable. Read warnings and component statuses. |
| `experimental` | Research result with explicit scope or reliability limits. |
| `unsupported` | No approved combination, method or comparison. |
| `missing` | No matching observation or issued result for this request. |
| `stale` | The series exceeded its review threshold, a build is superseded or the last valid output is being served after a failure. |
| `error` | Operational failure, invalid publication or exhausted resource budget. |

An unavailable but valid research request can return HTTP 200 with an explicit state and no estimate. Incorrect resource IDs return 404. Incompatible comparisons and inactive snapshot pins return 409. Invalid inputs return 422. Other limits include 413 for oversized input, 415 for non-JSON scenario requests, 429 with Retry-After for simulation contention, 503 for unavailable required stores and a generic 500 on unexpected errors. Error responses omit input values and exception details. Infrastructure may reject malformed HTTP before it reaches the application.

### Warehouse and health

| GET | Contract |
|---|---|
| `/status` | Same payload as health. Includes reviewed date, latest successful warehouse collection timestamp, latest refresh attempt, registry identity, selected entry and output counts, module states and degraded sources. |
| `/countries`, `/indicators` | Approved ISO3 codes and indicator discovery. Filter indicators by country, provider and frequency. |
| `/series` | Filter by country, source, indicator, series_id, frequency, freshness and overlapping start/end dates. Returns exact provider definitions, attribution, use notes, unit, base, cadence and coverage. |
| `/observations` | Requires country and series_id. Optional start/end filter period starts. Optional frequency asserts output frequency. Supports registered native, yoy, mom, qoq, change_pp and monthly_mean transformations. Supply snapshot_id to require the active snapshot. Eligible revisions and parent IDs are selected before pagination. The context describes the whole date slice. |
| `/overview` | Country summaries. The optional as_of cutoff uses strict information evidence. |
| `/comparisons` | Annual indicator and year, optional repeated countries and source. Inconsistent calendars and definitions have separate panels. Set require_comparable=true to reject unsuitable rankings. |
| `/outlooks` | Annual IMF indicator by country, optional start_year, end_year, edition and as_of. Maximum 100 years. Separate historical, staff, forward-estimate and explicit projection classes. |
| `/revisions` | Native series_id and optional as_of. Returns observed changes between archived cuts with before/after values, releases and evidence. A missing event does not establish a series was never revised. |
| `/sources` | Source-level mode, latest check and complete day, refresh result, manual limitations, failed count and stale analytical series count. |
| `/quality` | Warehouse QA, optionally by source, country or series_id. Counts include archived vintages. Analytical supplements have separate coverage under series. |
| `/runs` | Collection and refresh receipts, restricted to identifiers, status, times and counts. Filter by kind or source. A refresh run can span multiple providers. |

Latest-revised history is the default. `as_of` is an inclusive information day or a timezone-aware instant. Date-only evidence is excluded on the same day as an intraday cutoff. Local first-seen observations are hidden before receipt. No assumed lag is applied to observation queries. A historical date range alone cannot recreate a vintage. [Analytical conventions](ANALYTICS_METHODS.md) explain the units and calendars. Provider projections remain outside the observations route. Registry and quality dates are tied to the reviewed snapshot, without live calls to providers.

### Evaluation lab and model results

| GET | Contract |
|---|---|
| `/models` | Filter by task (monthly, nowcast, scenario), country, target, horizon or stage. Set history=true to include superseded monthly builds. Model availability for evaluation is distinct from inference_status. A baseline or challenger can be scored without an operational fit. |
| `/models/detail` | model_id selects versioned parameters, method, training range, dependencies, feature and implementation hashes, artifact checksums, windows and evaluation metrics. |
| `/backtests` | model_id, optional split, start/end origin dates and pagination. Each row records actual, forecast, signed error, cutoff, target, training length, outcome publication when known and evaluated intervals where supported. |
| `/backtests/compare` | left and right model IDs. Matches test records on information date and economic period. Rejects different model tasks, countries, targets, definitions, units, horizons, stages, information bases, snapshots, outcomes or publication references. Reports omitted counts and recomputed paired metrics. |
| `/nowcasts` | USA, optional stage 1–3 and cutoff. These are timestamped ALFRED reconstructions. No verified contemporaneous issuance claim. Historical scoring origins live in backtests. |
| `/forecasts` | Optional country, target, horizon, cutoff and history flag. Targets are usa_cpi, ind_cpi, usa_ip and usa_unemployment. Missing US CPI continuity prevents current issuance. Poor unemployment performance is flagged. |
| `/regimes` | USA quarterly rule history, state runs, transitions and diagnostic screening. Unsupported mixture probabilities are null. |
| `/breaks` | target is usa_gdp, usa_cpi or ind_cpi. PELT dates are retrospective. Method changes are separate. |
| `/inflation/decomposition` | country and optional period as month start. Defaults to the latest archived panel. Check the nested status before interpreting an effect. Missing contributions remain null. |
| `/inflation/history` | Descriptive monthly CPI YoY for India from the checked MoSPI supplement. US histories use the observations endpoint. Series include retrieval dates, provider keys and source URL. Known conflicts are separated from plotted observations. [Coverage notes](../reports/16_inflation_coverage.md) |
| `/scenarios` | Current US input guardrails, cutoff and limitations. |

`cutoff` on issues is an upper bound on the information date. The UTC `recorded_at` is the actual local processing time. A `retrospective_backtest` uses historical data to recreate an origin. A `retrospective_nowcast` is an archived reconstruction with a verified ALFRED information set. A `monthly_issue` is a saved projection for a future target at creation. Evaluation of monthly issues used latest revisions and a hypothetical release lag. It is never relabelled as verified real-time. Institutional WEO estimates are a separate data product.

Each model ID identifies an evaluation episode, family and stage or horizon. Earlier monthly versions can share a version name and differ in implementation and artifact hashes. The latest validated study by creation time is the current selection. Underlying fits remain distinct from evaluation entries. Training metadata refers to the linked issue fit or final evaluation fold if no production fit exists. For nowcasts the stored calibration window refers to earlier released target quarters, updated at each stage. Without a calibration method the corresponding window is absent. The original GDP fits did not record full dependency versions. Their registry labels current inspection versions separately. The scenario registry uses a locally verified reproduction. Read [GDP](GDP_NOWCAST.md), [monthly forecasting](MONTHLY_FORECASTS.md) and [scenario methods](SCENARIOS.md) for study-specific designs.

Errors are prediction minus outcome. Skill is fractional MAE reduction versus persistence. GDP nowcast direction compares nonzero growth signs. Monthly and scenario direction compares changes relative to persistence. Flat movements are excluded. Only intervals actually issued in a test contribute to empirical coverage and mean width. Matched comparisons suppress unpaired skill figures. Do not pool repeated stages as independent outcomes.

### Conditional simulation and exports

`POST /scenarios` is the only non-GET operation. Send one [scenario specification](scenario_spec.schema.json) with a known Content-Length up to 4096 bytes. The validated model supports the US only, one changed exposure and 1–4 quarterly steps. The implementation date is the future quarter close naming the exposure month. Use percentage points for payroll YoY. Funds accepts percentage points or basis points. The response contains baseline, conditional values, paired differences and uncertainty, including the input, assumptions and model provenance. These conditional associations are unsuitable for causal inference. No coefficients or files can be supplied.

The runtime evaluates a frozen local panel and precomputed block draws, without fitting or writing. One simulation can run at once. A process-wide sliding budget allows eight requests per minute. Cached calls also count. A bounded 32-entry cache includes the snapshot, model, cutoff and validated specification. Fixed horizon, body, draw and worker limits bound work. There is no hard wall-clock interrupt or per-user quota.

The dashboard offers **Export PDF** for US, India or combined editions. `POST /reports/brief` accepts JSON with `scope` (`USA`, `IND` or `both`), `snapshot_id`, `registry_id` from the status envelope and optionally the last validated US `scenario` specification. The response is an attachment with type `application/pdf`. The local renderer uses one immutable generation and a single writer. A mismatch or stale model returns 409. Invalid choices return 422. Busy generation returns 429. No files, URLs or economic data are accepted from callers. Scenario requests reuse the bounded simulation path. The binary is generated in memory with no upload or retention on the server.

The [Perspectives](ANALYTICS_METHODS.md#perspectives) section uses `GET /perspectives`. It accepts `country` (USA or IND) and optional `years` (1, 3, 5), `spending` (30–100), `pay_raise` (−10 to 25), `nominal_growth` (−5 to 15) and `balance_shift` (−5 to 5). Units are percent except for the last parameter, in percentage points. The response uses dated pairs. Household values are monthly pay and basket cost per 100 of initial pay. Industry values are GDP and industrial production growth. Annual values are GDP and GDP per person growth. The two debt paths hold the reported and adjusted balances respectively. Missing readings stay null.

The report request also accepts `perspectives`, a mapping from economy code to these five numeric settings. Omitted settings use the same examples as the dashboard. The report recomputes the series from the validated edition. Internal identifiers remain part of the request and never appear in the printed report.

`GET /inflation/purchasing-power` takes `country`, first-of-month `end`, and `years` of 1, 3 or 5. The starting index must exist. For one local currency budget of 100, the original basket now costs 100 times the final index divided by the starting index. The purchasing power line uses the reciprocal ratio times 100. Every point uses the same registered monthly CPI series, preserving missing values. The official India link is used only for the headline index.

The Next.js relay no longer exposes CSV. For compatibility with local scripts, FastAPI-only `GET /exports/coverage` and `/exports/metrics` return CSV with fixed filenames and `X-Total-Count`. Optional country, offset and limit (default 100, maximum 200). Only locally computed aggregates, scores, attribution and methods are exported. Raw provider observations, release documents, detailed prediction histories and scenario receipts have no CSV route. Check upstream terms before sharing. Access to a local API does not confer redistribution rights.

## Offline operations and trust

```powershell
& $py -m meridian.service plan
& $py -m meridian.service train
& $py -m meridian.service infer
& $py -m meridian.service index
```

Run these after a reviewed update. No schedule is installed. The batch controller checks the approved monthly and ALFRED designs. It permits a first fit or a newer usable target month or quarter after all method-specific history and freshness guards. An unchanged target with a changed training key waits for review. Inference checks the current inputs and saved issue IDs. A new approved ALFRED cut can reuse its matching trained model. Existing monthly models have no external predictors. The [full offline modules](../src/meridian/models/) remain the reproduction path for a new methodology version, historical evaluation, scenarios or analytical studies. The short schedule of verified cutoffs must be extended with evidence before new dates become eligible.

The operator runs `index` against trusted outputs in `data/models/` and the published warehouse. It verifies fingerprints, schemas, receipts and linked issue and evaluation identities. Structure and inflation result bundles are pinned by the reviewed report hashes. Scenario bootstrap preparation is offline. Identical published snapshots and designs reuse the existing simulation panel. The registry under `data/service/registries/` is content-addressed and retained. `data/service/CURRENT.json` changes atomically after validation. An earlier registry file remains on disk when a new one is selected. No artifact path, training call or index mutation is accepted over HTTP.

The service reads only typed JSON and the established warehouse and intake contracts. It never loads uploaded pickle, joblib or executable model files. Trust begins with the local operator and filesystem. Hashes detect accidental corruption and are not signatures. Keep the repository, reports, model folders and pointers writable only by trusted accounts. Do not index a copied or user-supplied artifact directory without independent verification.

The worker checks pointer digests at request boundaries. A failed reload retains the previous generation with `X-Meridian-State: stale` and a health warning. Different warehouse and model snapshots mark model outputs stale and disable live simulation. A failed batch is recorded with a safe status, and last successful dated outputs remain identifiable. A fresh successful index clears that failure. Initial warehouse failure yields 503. Reload is serialized and can briefly block other requests. Snapshot content is trusted immutable between pointer changes.

This is a single-machine research service. It has no authentication, TLS termination or remote access policy. The launcher binds 127.0.0.1, disables raw access logs and proxy header trust, and limits concurrency to 24. Application logs contain route templates, status codes and timings only. CORS is off by default. `--dev-cors` allows only localhost or 127.0.0.1 on port 5173 without credentials. No browser UI or external hosting is included. Do not expose this listener to a shared network.
