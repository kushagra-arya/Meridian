# Local backend verification

The native Windows Uvicorn smoke run exercised all **25 application operations across 24 paths** over IPv4 loopback. It also fetched the generated OpenAPI document, which is excluded from the count, and closed the temporary listener. The active warehouse review date is December 27, 2026.

| Check | Observed result |
|---|---|
| Full offline suite | 186 passed, including 16 service tests |
| Runtime and dependency checks | Ruff clean for service, smoke script and service tests. pip check passed |
| Registry publication | Two consecutive builds gave the same content digest |
| Batch plan, train and infer | Each found 12 unchanged paths and 3 missing US CPI horizons. No new issue or fit was required |
| Model inventory | 95 current evaluation entries, including 69 monthly, 18 nowcast and 8 conditional or baseline scenario entries |
| Earlier builds | 69 additional monthly evaluation entries preserved, 164 total |
| Outputs | 9 current monthly issues, 9 earlier monthly issue records and 3 distinct ALFRED reconstruction dates |
| Economic coverage | 10 countries, 244 series definitions, 235 canonical QA records and 348 local collection or refresh receipts |
| Evaluation lab | 14 shared third-month test origins for the US GDP Ridge and persistence comparison |
| Conditional scenarios | Point and interval results matched the offline implementation for the 50 bp impulse at all four horizons |
| Failure drills | Labelled test doubles exercised publication failure, last-good retention, sanitized internal errors, unavailable startup and throttling |

The public status is partial. The current US CPI forecast is withheld, unemployment forecasts are experimental and India has no GDP nowcast or conditional simulator. No live mixture probabilities were accepted. CPI effects are limited to reconciled US months. The annual WEO history has one edition. See [API contracts and limitations](../docs/API.md).

The registry is local. Original GDP fits did not record package versions, so inspection versions are explicitly labelled. No simultaneous writer deployment, public authentication, TLS, external storage, raw redistribution clearance or live scheduler was tested or enabled.

- Snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`
- Registry `11e133d78575bf80dc83d4bcdc689d76846f1d1edba7cdf1d41f1a23df36d353`
- Reproduce using `python -m meridian.service index`, `python scripts/check_api.py` and `python -m unittest discover -s tests` from an activated environment.
