# Reproducing the Phase 03 collection

From the repository root, use the existing native CPython 3.12.10 environment. This is a fixed campaign. There is no daily process, model, warehouse or transformation here.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian backfill --plan
& $python -m meridian backfill --pilot --dry-run
& $python -m meridian backfill --pilot --resume
& $python -m meridian backfill --resume
& $python -m meridian backfill --report
```

The full run requires successful US, India and global pilot checkpoints. On a new machine the local RBI extracts must be prepared separately. Credentials stay in .env. FRED_API_KEY serves both US APIs. Only the national API uses MOSPI_USERNAME and MOSPI_PASSWORD. Missing or rejected credentials stop that route. Do not issue concurrent commands against the campaign.

## Scope and controls

- [Plan](../reports/03_backfill_plan.csv) was created before the first requests. Estimates are **not** actual record counts. Each line is one bounded job. Shared network estimates are allocated once per group. The [cutoff amendment](../reports/03_cutoff_amendment.csv) supersedes six final ALFRED dates. The original CSV and failure manifests remain intact.
- [Policy](../config/backfill.yaml) limits the campaign to 850 request attempts including retries and logins, 50,000,000 body bytes and 150,000,000 local archive bytes. Source caps apply independently. Request reservations precede network I/O. Unsettled attempts consume their full reservation after a crash. A global lock serializes writers. Storage checks include room for bookkeeping before publication.
- Phase 02 commands keep their smaller limits. The campaign overrides the window for named jobs only. FRED requests use up to 500 rows per page, daily series in calendar-year chunks and weekly in nine-year chunks. Month and quarter series fit under the cap. WDI requests one allowed indicator across selected ISO3 codes with a separate definition call. The real pilot sampled IND separately. Its 26 WDI rows also occur in a later cross-country response, so the raw query count exceeds WDI output by 26.
- Identical job hashes check the manifest and every stored file before skipping. Metadata and shared WDI, OECD and fixed-release responses are reused in memory within an invocation. Independent bundles may retain redundant bytes for replay. The summary gives physical file lengths and unique raw content separately. Byte counts exclude filesystem allocation overhead, TLS/HTTP headers, prior smoke runs, the virtual environment and files outside the campaign.
- Requested ranges and projected coverage can exceed actual observations. A real empty result is a completed, inspectable absence. Source nulls stay native. No placeholder rows, copied annual values, cross-base linkage or derived economic series were introduced.

## Inspection and restart

```powershell
& $python -m meridian backfill --source wdi --country IND,USA --series NY.GDP.MKTP.KD.ZG --from 2019-01-01 --to 2020-12-31 --dry-run
& $python -m meridian backfill --source alfred --country USA --series GDPC1 --resume
& $python -m meridian backfill --source rbi --series repo_week_end --resume
& $python -m meridian backfill --report
& $python -m unittest discover -s tests -v
```

Filters only narrow the fixed inventory. They accept an indicator name, stable ID or the exact code in the plan. Use --resume after interruption. A fully covered subrange is skipped. A new filtered subrange has its own checkpoint and does not mark the full job complete. Run the original range before relying on full-inventory coverage. Reporting is offline and rebuilds summaries for the full inventory. It does not fetch missing jobs.

- The root is `data/backfill/2026-12-27/`. Under `runs/<source>/<UTC-date>/<run_id>` each immutable bundle has manifest.json, registry.json, observations.jsonl and permitted raw objects. Use `python -m meridian validate-payload <run-folder>` to verify a bundle. [Run index](../reports/03_run_index.csv) paths are relative to the campaign root.
- The requests directory holds sequential reservations and final byte/status receipts. Events record every published run. Checkpoints record successful or empty jobs by query identity, independent of execution ID. A crash after bundle publication can be reconciled from the manifest. No corrupted bundle is silently replaced. Preserve the original if investigating an error.
- The git-ignored archive contains local economic observations. Reports contain coverage, period and provenance summaries. The catalogue's historical_coverage extension is separate from the Phase 01 evidence bounds. Nothing is automatically committed or published.

## Provider decisions and limits

**US.** The [BEA calendar](https://www.bea.gov/news/schedule/full) and [BLS calendar](https://www.bls.gov/schedule/2026/) supply the four release-day checks. The first three 2026 quarterly GDP advance dates and November CPI publication date each matched the provider vintage on the requested day. The information cutoff is date-level evidence, without a fabricated release time. Six selected series have short evaluation panels from 2023 at five July–November 2026 month ends and a December 26 cutoff. The requested December 27 snapshots returned 400 while the US calendar was still on December 26. Only that last date was narrowed. US weekly dates are represented as ending weeks.

**Global.** WDI has a rolling 2025 endpoint in these responses. OECD uses ten explicit harmonised CLI keys in one data request following a structure check, separated by 61 seconds. IMF [WEO](https://data.imf.org/datasets/WEO) uses individual country and indicator requests with edition metadata and a bounded tail through 2031. The [FAQ](https://data.imf.org/en/Datasets/WEO/Frequently-Asked-Questions) explains country-specific actual cutoffs. Preserve the confirmed October 2026 edition independently. Earlier WEO editions had no approved historical download route, so no entire workbooks were fetched. Use the actual and future indexes separately. Treat all unresolved forecast splits as non-actual.

**India.** Only audited national selections were retained. Legacy CPI uses the verified 2012 basket with the original Back General and Current consumer food price definitions. The workbook confirms group 7 for food. Unfiltered Back results are matched on exact subgroup, state and sector because group 8 returned no match even for a known period. Annual CSV checks returned headers only. The JSON fallback uses annual CPI pages and month-specific sectoral mining queries for IIP. For 2012 CPI the annual cross-section failed validation, so a smaller monthly query was selected. The national 2024 CPI weights are release metadata attached to the January records. No synthetic monthly weight history. Only the audited issues of rebased CPI, IIP and NAS were supported. These are sparse comparisons, not a continuous rebased panel.

**RBI.** Six local inputs were transcribed from the approved [weekly statements and bulletin tables](../reports/01_source_audit.md#rbi-manual-tables). They contain only the 24 inspected cells. Each carries the original issue URL and date. The files are private in data/manual, named in the campaign policy. Follow [the extract specification](INGESTION.md#manual-rbi-input) for preparation. No scheduled RBI access, automatic file download or INR/USD import is implied.

## Evidence checks

The real three-job pilot returned 4 GDPC1, 6 NAS and 26 WDI records. Its identical repeat made no requests. The offline suite separately uses synthetic fixtures for interruptions before checkpoint publication, clean restart, duplicate suppression, rate limiting, tamper and corrupted input rejection, bounds and manifest reconciliation. Those fixtures never enter the historical archive.
