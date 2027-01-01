# MERIDIAN end-to-end QA

The demo gate covers a **trusted local Windows workspace** with the 27 December 2026 reviewed snapshot and validated model registry. Demo-ready means the foreground launcher verifies and serves that snapshot through the native API and frontend, supported screens render actual evidence, unavailable requests fail clearly, and an interrupted update preserves the last verified data and forecasts. This gate is for a local demonstration.

| Verified input | ID |
|---|---|
| Warehouse | `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd` |
| Registry | `11e133d78575bf80dc83d4bcdc689d76846f1d1edba7cdf1d41f1a23df36d353` |
| Scope | 10 countries, 244 series definitions, 95 current evaluation entries, 9 monthly forecast issues and 3 retrospective nowcast dates |

## Results and acceptance

| Check | Result |
|---|---|
| Full Python suite | 186 passed, 0 failed. Includes isolated source failures, interrupted publication and rollback, quarantine rejection, as-of cutoffs and artifact integrity. |
| Frontend unit suite | 27 passed, 0 failed. Includes same-snapshot registry invalidation and contrast checks. |
| Ruff, TypeScript lint and typecheck | Passed. The frontend lint command checks strict types and unused declarations. |
| Production build and live API | Passed. Native configurable ports, 25 application operations across 24 paths. |
| Browser on real data | All 10 screens in both themes at 1366 × 768 and 390 × 844. Also checked the overview at 1440 × 900, keyboard search and dialogs, preserved zoom, real scenario requests and annual comparison panels. Screenshots are local in the ignored test folder. |
| Browser evidence and failure cases | 7 passed. Test-only network interception covers loading, outage and retry, failed refresh and changed registry. Empty historical queries, malformed scenarios, touch navigation, bounded pagination and CSV responses use the real service. |
| Registry publication and recovery | Swapped between two validated saved registries for the same warehouse via a temporary pointer. The invalid-pointer fixture kept dated forecasts available with a stale marker. Recovery reloaded the valid generation. |
| Scheduler integration | The PowerShell refresh wrapper’s dry run exited 0 with zero provider requests and zero writes. FRED was due, MoSPI release and RBI were manual. An interrupted candidate in the isolated refresh suite left the prior CURRENT pointer and its verified archive readable. |
| Startup and teardown | Preflight, developer mode and production startup passed on API 8766 and frontend 3141. Equal ports yielded a clear error. Ending the foreground launcher closed both QA listeners. |

An initial Python run coincided with source edits and failed the repeat-build identity test. Rerunning against a fixed tree passed. Starlette emits a test-client deprecation warning for HTTPX. These tests and the separate native HTTP smokes passed with the pinned client.

## Verified representative readings

The [audit script](../scripts/audit_workspace.py) compares real browser-facing relay responses with the validated registry and read-only DuckDB. For FRED, ALFRED, WDI and IMF spot checks it also verifies run digests, reopens the retained provider response and matches its exact native label and value. Official release and formula evidence is recorded in the source reports.

| Product area | Reconciliation |
|---|---|
| Overview and Explorer | US November 2026 CPIAUCNS was 336.040 against 324.122 a year earlier. The API’s 3.6770105% YoY agrees with that quotient. October 2026 YoY is absent because October 2025 is missing. US real GDP for 2026 Q3 is 24,663.360 billion chained 2017 dollars at SAAR. SAAR describes the level. The overview’s growth reading is YoY. |
| Compare and IMF outlook | WDI India CPI inflation for annual label 2024 is 4.9530355%, with ranking disabled. The 7.011559% IMF India GDP projection covers April 2026 through March 2027. It is an annual fiscal target, scoped to the October 2026 WEO edition and excluded from the historical observations endpoint. |
| Nowcasting and revisions | ALFRED withheld Q3 GDP before October 29 and returned 24,611.077 billion chained dollars on that date. The US M3 Q4 nowcast is a separate reconstructed 1.9622% YoY for the December 26 cutoff. The 80% range is 0.52% to 3.40%, with an exploratory 95% range. India’s GDP nowcast is unavailable. |
| Forecasts and Model Lab | The India CPI 6M estimate is 4.8672% YoY for June 2027, from the December 2026 cutoff, with the 95% range withheld. Monthly evaluations are pseudo-real-time using latest revisions. The ALFRED third-month evaluation matches 14 common test origins against persistence, using same-vintage first-release growth. The backtest and forecast records remain separate from actuals. |
| Inflation Lab | BLS November effects sum to 3.677 percentage points, with a rounded-index residual of 0.00001051 pp. Relative importance is a dated reference and is not used to compute the effects. November India weights cover the reference month only, with 63.21% represented in the warehouse subset. India’s fuller statement has descriptive division rates without reconciled effects. |
| Regimes and breaks | The Q3 2026 US rule uses 2.283% GDP YoY and 3.738% quarter-end CPI YoY. The display uses the retrospective slowdown label and withholds mixture probabilities. India CPI shows two primary retrospective candidates, and the 2025 basket change remains documented separately. |
| Scenario and Observatory | The stored conditional US model’s +50 bp sustained scenario changes the 2027 Q4 path by +0.00912 pp. The paired 95% range crosses zero. Baseline and perturbed paths carry the same GDP YoY units and attach a cutoff and assumptions. The active snapshot contains zero quarantined rows. The legacy India CFPI is stale, and the RBI route is manual. |

The checked UI uses calendar-aligned gaps without interpolation. Missing and partial rows remain distinct from numeric zero. Provider estimates, official projections and model outputs are identified separately. See [the release audit](01_source_audit.md), [warehouse evidence](04_data_quality.md), [vintage review](05_model_readiness.md), [forecast evaluation](09_forecast_evaluation.md), [inflation evidence](11_inflation_decomposition.md) and [scenario evaluation](12_scenario_modelling.md).

## Measured local performance

On this machine with an already running backend, three fresh Chrome contexts reached the overview chart and visible heatmap in **304–379 ms** from navigation. Resource timing counted 10 JavaScript requests and roughly 1.34 MB decoded, including the lazy chart library. Initial data was 13 responses and 504 KB decoded. The full local production static JavaScript output measured 1.45 MB across 11 chunks. These are loopback samples, separate from cold process startup. The final production build reported 0.69 seconds for compilation and 2.9 seconds for TypeScript, plus page collection and optimization.

| Representative relay request | Local observation |
|---|---:|
| Status | 2.8 ms median over 5 calls, 714-byte JSON |
| US overview | 10.2 ms median over 5 calls, 72 KB JSON |
| Observations | 4.0 ms median over 11 calls of mixed sizes, 51.8 KB for the sample five-year CPI query |
| Annual comparison | 3.7 ms on one call, 35 KB JSON |
| Sustained-rate scenario | 5.4 ms on one call, including the relay |

Default Explorer, overview and forecast charts send dates to the API. Daily choices have shorter presets and an enforced 2,000-row browser ceiling. Forecast and model pages keep pagination and matched lookup. The relay carries a generation ID so a client cannot silently combine results from two model registries even when the warehouse ID agrees. Scenario computation uses the indexed model and bounded draws. Browser timing was sampled before patching Python dependencies. The same frontend and real-data checks were rerun after the patch.

## Security and distribution

- Verified Git exclusions for credentials, private snapshots, registry and build artifacts. The frontend uses a same-origin allowlisted relay and keeps the upstream origin server-side. The relay checks loopback Host, same-origin scenario posts and body size before contacting FastAPI. Expected validation failures return sanitized HTTP responses. No arbitrary path, model file, SQL or training operation is exposed through the UI.
- Warehouse queries use read-only DuckDB with bound filters, and artifacts use checksummed typed JSON. Exports have fixed names, bounds and only approved coverage or aggregate evaluation columns. Backend review includes trusted hosts, restricted development CORS, loopback binding, scenario rate limits and log redaction. An active current snapshot is available even when all providers are offline.
- `npm audit` reported zero advisories. The initial Python scan reported 125 advisory matches across nine packages, including duplicate IDs. Upgrading FastAPI, Starlette, AnyIO, certifi, idna, pypdf and Python packaging tools reduced the follow-up scan to one advisory in one package. The scanner listed no fixed LightGBM release for `CVE-2026-92786`. The current workflow accepts only trusted local artifacts. The editable MERIDIAN package is outside the scanner, and public exposure remains out of scope.
- Reviewed the recorded FRED owner notices, WDI CC BY defaults and contributor exceptions, IMF WEO terms, OECD reuse limits, and manual MoSPI/RBI evidence. Third-party terms remain provider-specific. No snapshot, release copy, screenshot or export was uploaded. Local CSV availability grants no onward distribution rights. [Series catalogue](../config/series_catalog.yaml).

## Known limits and reproduction

The local demo includes US and India data, annual comparison for all ten economies, experimental US nowcasting and scenarios, scoped monthly forecasts, retrospective regimes and breaks, and limited inflation accounting. Data Observatory explains stale series and manual sources. India GDP nowcasting and simulation, the current US CPI forecast, and unreconciled CPI contribution periods remain explicitly unavailable. Monthly unemployment issues are experimental. Local Chrome covered the tested laptop, desktop and touch-emulated sizes. There was no independent assistive-technology audit, public security assessment, or real scheduled task execution.

Run from the repository root with the reviewed private archive.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
ruff check --no-cache src tests scripts
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/check_api.py
.\.venv\Scripts\python.exe scripts/check_workspace_reload.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/refresh.ps1 --dry-run
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1 -ApiPort 8766 -WebPort 3141 -Production
```

In a second window while the demo is running, run the provenance audit and frontend checks.

```powershell
.\.venv\Scripts\python.exe scripts/audit_workspace.py --port 3141
Set-Location frontend
$env:MERIDIAN_TEST_URL = 'http://127.0.0.1:3141'
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:browser
npm.cmd run test:failures
npm.cmd audit --json --cache .next/audit-cache --fetch-retries=0
```

Python advisory checks used `pip-audit==2.10.0` installed under the ignored data directory, with `--path .venv/Lib/site-packages --skip-editable --timeout 8 --cache-dir data/audit/advisory-cache --format columns`. See the [native launch and scheduling notes](../docs/LOCAL_WORKSPACE.md).
