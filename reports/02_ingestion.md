# 02 · Bounded ingestion acceptance

Windows, CPython 3.12.10, 27 December 2026 UTC. This phase adds source adapters, validated local run bundles and a repeatable CLI. [Machine-readable evidence](02_smoke.json) lists the latest successful run for each selection with periods, checksums, response sizes and provenance. No historical crawl, modelling, UI, warehouse or deployment was run.

## Live results

| Route | Scope tested | Observations | Credential |
|---|---|---:|---|
| FRED | US GDPC1, Q1–Q2 2025 | 2 | FRED_API_KEY |
| ALFRED | US GDPC1, Q4 2023–Q1 2024 as of 2024-06-30 | 2 | Same key |
| World Bank WDI | India real growth, 2023–24 | 2 | None |
| IMF WEO | India FY2025/26 actual and FY2026/27 projection, October 2026 edition | 2 | None |
| MoSPI API | Combined CFPI and mining, January 2024, separate legacy bases | 2 | MOSPI_USERNAME, MOSPI_PASSWORD |
| MoSPI releases | Two quarterly real GDP cells, November CPI and October IIP | 4 | None |
| OECD | US monthly CLI, Jan–Feb 2025 | 2 | None |
| RBI controlled CSV | One manually transcribed repo observation from the Dec 25 WSS | 1 | Local file |

The final online suite passed **10/10 checks**, with 16 observations in 15 data and metadata responses. Login exchanges are excluded. All 16 matched the previous successful observations, with zero revisions. The first IMF attempt failed on an unrelated localized metadata field. The parser now resolves only required SDMX attributes and rejects changes to required dimensions. The failed run remains separate. The single RBI check is outside that suite. No native RBI workbook or automated API was verified.

The ingestion allowlist contains **183** of the 192 audited mappings. They comprise 163 API selections, 14 pinned public release selections and six controlled RBI selections. Testing a route does not prove every possible mapping or period. The 14 release mappings were also exercised in memory using three matching document fingerprints. The Phase 01 legacy mining receipt link was corrected from a manufacturing subsector to the mining record in the same real sample.

An additional India WEO CPI check returned one FY2025/26 observation. The series metadata had a fiscal cutoff but omitted reporting months. Its April–March interpretation uses the October 2026 India note and is flagged fy_from_edition_note. This check is separate from the ten online smoke selections. All 23 run bundles passed schema and checksum verification, including 22 successful runs and the initial IMF failure manifest.

The Windows setup and dependency check passed. The offline suite passed 32 tests, including malformed and missing payloads, credentials, retry limits, changed schemas, ISO3 restrictions, temporal semantics, revision handling, manual input, tamper detection and dry-run behavior. The project and local outputs were checked for the configured credential values. Raw inputs, local bundles and .env remain ignored.

## Limits and next action

- The private NAS API, rebased CPI/IIP API routes, exhaustive item retrieval, unverified RBI network access, BLS weights and alternate H.10 intake stay disabled. Run `python -m meridian providers` for reasons. Supported release PDFs fail closed if reissued.
- WEO permits a bounded single-key tail. Only confirmed actual cutoffs and edition projection labels are classified. Other staff estimates carry an unresolved projection flag. New calendars and editions require review. Exact limits are in the [series catalogue](../config/series_catalog.yaml).
- Local run storage is private. Provider rights must be checked again before wider retention or distribution. Raw MoSPI and RBI files are excluded from the ingestion archive. Local import is an operator-controlled procedure.
- Offline tests cover synthetic normal and failure paths. Run `python -m unittest discover -s tests -v` independently from the [live checks](../docs/INGESTION.md).

After separate Prompt 03 instruction, the following is a **bounded first backfill slice** using the implemented fetch command. It requests four quarterly observations for one series. Run with `--dry-run` for a plan. The wider backfill planner, checkpoints and scheduler belong to later prompts.

```powershell
.\.venv\Scripts\python.exe -m meridian fetch --source fred --country USA --series GDPC1 --from 2023-01-01 --to 2023-12-31 --limit 4
```
