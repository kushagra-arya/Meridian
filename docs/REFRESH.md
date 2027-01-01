# MERIDIAN operations · native Windows

**Default state is local.** Nothing registers a Windows task, pushes to GitHub, provisions a runner, uploads a file or pays for storage. Run from the project root with the pinned environment. The PowerShell wrapper locates the root even when the caller is in another directory.

The [native workspace launcher](LOCAL_WORKSPACE.md) and refresh wrapper are separate entry points. Snapshot publication is visible through the API and Data Observatory. A model-only registry publication also invalidates the displayed generation on the next workspace reload.

## Daily commands

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -m meridian refresh --dry-run
& $py -m meridian refresh
& $py -m meridian refresh --retry-failed
& $py -m meridian refresh --source fred --series GDPC1 --from 2026-01-01 --to 2026-09-30 --verbose
& $py -m meridian refresh --source wdi --country IND --series NY.GDP.MKTP.KD.ZG --from 2024-01-01 --to 2025-12-31 --dry-run
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\scripts\refresh.ps1 --dry-run
```

A successful check exits **0**, including no change, nothing due and advisory historical gaps. **1** means a partial result such as a failed optional route. Check stale and failed series and retry only after resolving a credential, access or schema problem. **2** means critical failure such as a rejected core provider, invalid date window, writer contention, insufficient disk space or failed publication gate. Task Scheduler exposes the wrapper's exit code. A failed lock cannot safely append to the other writer's log and reports its error on standard output.

The last JSON line is the automation summary. It includes the run and snapshot IDs, exit status, number of attempts, transferred body bytes, unresolved failures, stale count and whether the pointer changed. Verbose output adds sanitized JSON lines. No credentials belong in command arguments. Use .env or environment variables for FRED_API_KEY, MOSPI_USERNAME and MOSPI_PASSWORD. Do not share .env, restore files, private logs or raw responses.

The first run requires either a verified private snapshot or the reconciled [Phase 03 archive](BACKFILL.md). A missing initial warehouse is built offline. A missing pointer on an already initialized operational workspace requires investigation or restore. A clean checkout without economic data can run the offline unit tests only. Dry runs perform no source requests or application writes. A source filter forces just that source, even when the cadence is not due. Combine --series with --source, and --from or --to with a single series. Range repairs are limited to 1,096 days, daily inputs to 366 days, MoSPI API requests to three months, and 500 output rows per selection. WEO windows are edition-controlled. A truncated response fails the entire affected source batch.

## Refresh policy

[Operational limits](../config/refresh.yaml) apply alongside [provider policies](../config/ingestion.yaml). A run allows 150 attempts including retries and logins, 30 MB of bodies, a 30-minute request-start budget and a 512 MiB disk reserve plus transfer headroom. Requests are serial. Metadata, native units, seasonal adjustment, supported dimensions and release identity are checked. Transient failures get at most two bounded retries with backoff, jitter and Retry-After handling. Never bypass an authorization rejection or throttle.

| Route | Due policy in UTC | Scope and limitations |
|---|---|---|
| FRED · core | Daily | Recheck metadata and the last 35 days for daily financial data, 112 days for weekly credit, approximately 12 months for monthly releases and eight quarters for GDP. Automatic bounds include the containing source period. Explicit starts round forward to prevent overfetch. |
| WDI · core | Every 30 days | Definition and recent three-year lookback, aligned to year labels. Batch the approved countries by indicator. Keep nulls explicit. |
| ALFRED | Every 28 days | Only the six approved vintage-panel series. Use yesterday's fully closed US information date. Monthly lookback 455 days and GDP 730 days. Preserve each real cutoff separately. This cannot supply uncollected past first releases. |
| IMF WEO | Seven days in April and October, otherwise 30 | Check a single approved key and its release metadata first. A changed edition or changed probe triggers bounded per-key retrieval. Preserve original editions. An unsupported flow, calendar or base requires review. No download of a full WEO file. |
| OECD CLI | Every 30 days | Validate structure then request an explicit country selection for approximately one year. Keep a 61-second interval between calls. Stop on throttling. |
| MoSPI legacy API | Every 90 days | Recheck the last evidenced month of each legacy selection, not all history. No inferred link to current bases. |
| MoSPI rebased releases | Manual | Review a new official issue, its hash, exact table, base and calendar. A dated PDF cannot discover its successor. Keep the old releases until reviewed intake is available. |
| RBI | Manual | Prepare a [dated, reviewed local extract](INGESTION.md#manual-rbi-input) from the official statement. Automatic DBIE download is disabled. |

For RBI, validate the private input using `import-rbi` then promote only a previously approved table and period. A new issue or changed column layout requires a reviewed mapping before import. The following checked example uses the local December 2026 WSS extract.

```powershell
& $py -m meridian refresh --source rbi --series repo_week_end --file data/manual/wss5-20261225.csv
```

Once a quarter review the [freshness file](../reports/06_freshness.csv), historical [gap register](../reports/03_gaps.csv), metadata and newly announced benchmark revisions. Reconcile a specific older interval with an explicit bounded repair. For changes outside those bounds, prepare a separately approved historical campaign. A local **full integrity scan** runs before refreshing, without provider history downloads. Older remote changes outside the lookback can be missed. Recheck licenses before any broader retention or redistribution.

## Publication, recovery and monitoring

- One warehouse writer lock protects refresh and rebuild. Each attempt appends under `data/operations/runs/<id>/`. Retain start.json, events.jsonl, provider results, immutable bundles and result.json. The state and freshness files are repairable control records. Every selected series is checked against the actual warehouse and approved mappings.
- No new snapshot is created for an identical value, status, unit, definition and release. New release IDs remain separate. Unknown status, incompatible metadata, withdrawals and source schema failures require review. Only a complete successful provider batch can contribute to the candidate. A failed core source holds all changes. A failed optional source leaves its prior data readable while independent changes can advance.
- A candidate replays the immutable archive plus all accepted delta manifests, preserves the existing version when later pulls agree, and replaces a revised same-release slot only in the new snapshot. The prior snapshot and raw metadata remain available. A static Phase 04 check that receives a verified correction is explicitly marked superseded. Original release references stay recorded.
- Required QA includes manifest reconciliation, unit and key integrity, source/derived lineage, period and forecast isolation, zero quarantine, all ten WDI growth economies, and at least 60 US GDP levels. Candidate DuckDB is reopened before the atomic CURRENT.json switch. An interrupted pre-commit candidate is unreferenced. An interrupted run is recorded on restart. The pointer governs recovery, never a partially written staging directory. Re-run refresh after an interruption.
- Changes trigger local point-in-time journal synchronization and an updated operational readiness matrix. Historical Phase 05 evidence remains tied to its review boundary. Regenerate the completion report with --gate after material changes. Freshness is relative to source reference dates and cadence, independent of HTTP success. Inspect stale flags even after exit 0. ALFRED has snapshot-only coverage. A manual data gap never becomes a synthetic update.

## Verification

```powershell
& $py -m meridian warehouse verify
& $py -m meridian warehouse query global
& $py -m meridian warehouse query us
& $py -m meridian warehouse query india
& $py -m meridian warehouse query outlook
& $py -m meridian.pit audit
& $py -m meridian.pit verify
& $py -m unittest discover -s tests -v
& $py -m meridian refresh --gate
```

The gate runs the full offline test suite, reopens and verifies the active warehouse, validates refresh bundles, recalculates module decisions and writes the [completion report](../reports/06_data_foundation_completion.md) and [JSON](../reports/data_readiness.json). A valid foundation requires usable common global data, an eligible deep-research economy, core health and passing integrity tests. A pass with limitations does not imply authorized modelling or a verified real-time backtest.

## Windows Task Scheduler · instructions only

No task is registered. After approval, open Task Scheduler → **Create Task**. Set the repository owner as the execution account. Select **Run whether user is logged on or not** for unattended use, supplying the account credential only in the Windows dialog if required. The account needs access to the D: drive, private data, .env, Python and outbound provider HTTPS. No elevation is required by MERIDIAN.

1. Create a daily trigger at **07:00 India Standard Time** on a machine configured for India time. Otherwise convert 01:30 UTC to the computer's local zone and check daylight-saving behavior.
2. Set the program to `powershell.exe`. Use these arguments for the current checkout.
   ```text
   -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "D:\Programming Stuff\Github Repositories\Meridian\scripts\refresh.ps1"
   ```
3. Set **Start in** to the repository root. Choose **Do not start a new instance**. Optionally select **Run task as soon as possible after a scheduled start is missed**. Allow more than 35 minutes for provider pacing, requests and local verification.
4. A closed terminal is fine. A powered-off machine cannot run. Sleep requires a supported, permitted wake timer or a later catch-up run. Verify Task Scheduler history and the local result file after the first execution. [Microsoft's scheduling documentation](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-startwhenavailable) explains missed starts.

## Optional GitHub Actions and durable state

The [workflow](../.github/workflows/meridian.yml) is local and unpublished. No job runs on cron by default. A manual dispatch defaults to offline hosted testing without private data. MERIDIAN_TEST_CRON=enabled allows scheduled tests only. The proposed `30 1 * * *` schedule is **01:30 UTC / 07:00 IST**. [GitHub scheduling](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) uses the default branch and may delay or drop runs. Hosted test runners are disposable. Private archive tests are skipped there. No Actions artifacts or cache are used as durable storage.

The only proposed durable design is an explicitly approved persistent Windows self-hosted runner with label meridian-persistent and a separate private checkout named by MERIDIAN_ROOT. Keep that checkout, .venv, data and writer lock on the same persistent local disk. Provision and review the exact main commit manually. Enable the protected meridian-local environment only on a trusted private repository. Set FRED_API_KEY and both MoSPI credentials in [Actions Secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets) without placing them in YAML. Enable MERIDIAN_DURABLE_REFRESH only after reviewing host security and provider terms. The job checks credentials, existing warehouse and installed revision. It never checks out into or cleans the data workspace. Choose either the Windows task or the self-hosted workflow. Neither is activated.

### Private state migration

Use only with trusted, permitted local storage. The ZIP is unencrypted. Keep it private, preferably on encrypted storage. An explicit local export includes backfill, manual extracts, intake, accepted refresh history, operational logs, point-in-time references and snapshot Parquet. It excludes .env, Git files, disposable audit responses and DuckDB files bound to old paths. Stop other intake processes and use the exact same reviewed project files, including the campaign reports and configuration, at the destination.

```powershell
& $py -m meridian refresh --export-state data/exports/private-state.zip
# On an empty, separate checkout only, after verifying the expected digest independently
& $py -m meridian refresh --import-state data/exports/private-state.zip --sha256 $trustedDigest
& $py -m meridian warehouse verify
```

Use a fresh filename for each export. A trusted SHA-256 is required outside the package. The importer rejects unexpected paths, oversized contents and existing managed directories. It validates every member hash, recreates local DuckDB views and verifies the snapshot before publishing the pointer. Keep the source backup until the restored copy has been checked. Migration never sends anything to another machine. All automated cloud synchronization and external transfer remain disabled.
