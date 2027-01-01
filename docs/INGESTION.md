# Running bounded ingestion

Use PowerShell at the repository root with CPython 3.12.10. Setup creates or reuses the native local environment. The CLI reads the reviewed Phase 01 mappings and the narrower [allowlist](../config/ingestion.yaml). A verified audit row can still have a disabled route.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian validate
& $python -m meridian providers
& $python -m meridian catalog --source wdi --country IND
& $python -m meridian smoke --dry-run
& $python -m meridian smoke --source wdi
& $python -m meridian smoke
& $python -m unittest discover -s tests -v
```

The same `python -m meridian` commands work after [cross-platform setup](../README.md#other-platforms). Each line of output is a JSON object for ingestion commands. Exit 0 means successful execution, 1 means a failed run or empty smoke check, and 2 indicates invalid arguments, unavailable routes or a rejected artifact. Inspect `state` for empty ranges and `truncated` for a provider page or selection stopped at the limit.

- Neither a dry run nor a catalogue listing contacts providers or writes application data. Dry runs check selection and bounds only. They do not verify credentials, remote availability or the contents of a local input.
- Put personal settings in the ignored .env file. FRED and ALFRED share FRED_API_KEY. MoSPI API access needs MOSPI_USERNAME and MOSPI_PASSWORD. Environment variables take precedence. Never paste the values in a command. See [.env.example](../.env.example).
- Each live smoke uses at most two emitted rows per query. The OECD structure and data calls are deliberately separated by 61 seconds. Do not run parallel copies or exceed account and network-wide quotas.
- All fetches require inclusive ISO dates. The range applies to the provider date for snapshots and weekly Wednesday observations, or the **start** of a month, quarter, calendar or fiscal year. For India FY2025/26 GDP use 2025-04-01. A query may include a future observation period from an already published outlook. No forecast is computed.

## Fetch examples

Run just the checks needed. Append `--dry-run` to any fetch or import to preview instead. The result limit is per series. It bounds output, while the provider may return a larger page, single-period table or pinned PDF. No cursor is persisted in this phase.

```powershell
& $python -m meridian fetch --source fred --country USA --series GDPC1 --from 2025-01-01 --to 2025-06-30 --limit 2
& $python -m meridian fetch --source alfred --country USA --series GDPC1 --from 2023-10-01 --to 2024-03-31 --as-of 2024-06-30 --limit 2
& $python -m meridian fetch --source wdi --country IND,USA --series NY.GDP.MKTP.KD.ZG --from 2023-01-01 --to 2024-12-31 --limit 2
& $python -m meridian fetch --source imf --country IND --series NGDP_RPCH --from 2025-04-01 --to 2027-03-31 --limit 2
& $python -m meridian fetch --source mospi --country IND --series iip_legacy_mining --from 2024-01-01 --to 2024-01-31 --limit 1
& $python -m meridian fetch --source mospi-release --country IND --series real_gdp --from 2026-04-01 --to 2026-09-30 --limit 2
& $python -m meridian fetch --source oecd --country USA --series leading_indicator --from 2025-01-01 --to 2025-02-28 --limit 2
```

Use the stable series ID, the registry indicator name, or a native code. Only WDI accepts comma-separated sets (up to ten pairs, checked before any request). Each pair is a separate bounded run. Output sorts by period, but the limit selects rows in provider order, which may be descending.

## Offline validation

Pass a run folder, its manifest, registry, observation file or saved raw payload. The verifier checks the whole bundle. A valid failure manifest still has state failed. This checks local integrity and schema, without pretending to certify the accuracy of a source.

```powershell
$run = Get-ChildItem -LiteralPath .\data\ingest\wdi -Recurse -Filter manifest.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1
& $python -m meridian validate-payload $run.FullName
```

## Manual RBI input

RBI has **no active network connector**. Use an official dated file or a checked transcription of one approved RBI table. Keep the original locally for reconciliation. Prepare one selected series per UTF-8 CSV or a values-only XLSX with exactly one sheet named RBI. This is a MERIDIAN extract layout, not a claim about RBI's native workbook. Use text cells to preserve precision.

```csv
source_url,issue_date,table,series,period,unit,value,status
```

Use the exact registry URL, release date, provider_dataset, canonical indicator, native YYYY-MM-DD (monthly YYYY-MM), unit_native, unchanged value and published/provisional/missing. Missing values may be blank, -, .. or NA. Reject formulas, HTML downloads, changed headers, outside periods, blended units and duplicate conflicts. Inputs are capped at 500 data rows and 1 MB. The issue and period allowlist comes from [reviewed evidence](../reports/audit_evidence.json). The operator must reconcile the values with the actual table. New issues require a reviewed mapping and reference before use.

```powershell
& $python -m meridian catalog --source rbi
& $python -m meridian import-rbi --file data/manual/rbi-wss5-reviewed.csv --series repo_week_end --from 2026-12-18 --to 2026-12-18 --limit 1
```

The example points at a private, one-row extract prepared locally from [RBI WSS 5](https://rbi.org.in/scripts/WSSView.aspx?Id=28927). It is intentionally outside version control. On another machine supply a reviewed extract first.
