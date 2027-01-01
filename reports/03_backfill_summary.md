# 03 · Historical collection

Campaign 2026-12-27. Checked 2026-12-27 02:18:47.107194+00:00 UTC.

**34,243 native rows across 174 series.** 32,974 numeric observations and 1,269 explicit missing markers. 332 of 332 planned jobs reconciled, including empty responses.

| Source | Series | Source rows | Archived rows | Distinct periods | Missing | Earliest | Latest | Requests | Response B | Raw B | Bundle B |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---:|
| alfred | 6 | 1426 | 1426 | 250 | 18 | 2023-01-01 | 2026-11-01 | 126 | 215718 | 214680 | 1664080 |
| fred | 15 | 25853 | 25853 | 25853 | 1238 | 1999-12-30 | 2026-12-22 | 113 | 2523117 | 2597911 | 25102834 |
| imf | 40 | 1253 | 1253 | 1253 | 0 | 2000-01-01 | 2031-04-01 | 40 | 449250 | 449250 | 1797813 |
| mospi | 3 | 2170 | 329 | 329 | 0 | 2012-01-01 | 2026-03-01 | 265 | 500583 | 0 | 460901 |
| mospi-release | 14 | 48 | 48 | 48 | 0 | 2024-04-01 | 2026-11-01 | 5 | 4118421 | 0 | 77308 |
| oecd | 10 | 3230 | 3230 | 3230 | 0 | 2000-01-01 | 2026-11-01 | 2 | 930477 | 9304770 | 12343455 |
| rbi | 6 | 24 | 24 | 24 | 0 | 2025-09-01 | 2026-12-12 | 0 | 0 | 0 | 29902 |
| wdi | 80 | 2106 | 2080 | 2080 | 13 | 2000-01-01 | 2025-01-01 | 18 | 475496 | 4639480 | 6616611 |

Disk inventory includes 2,804 files, 48,631,797 bytes including 17,206,091 B of retained source bodies. 569 HTTP attempts, 9,213,062 B received, 6 unsuccessful attempts. Counts cover the campaign only. Metadata and login exchanges count towards request budgets. Raw bodies can repeat across validated bundles.

Calendar planning grid: 34,573 potential slots. Observed: 33,067 source-series periods and 32,817 periods after matching US current and vintage series. The grid includes partial publication windows and weekday placeholders, not a claim that those values exist. Dates describe non-null period starts. Source rows count distinct data queries before filtering, plus selected cells in fixed issues and manual extracts. No filled values. See [series coverage](03_series_coverage.csv), [country coverage](03_country_coverage.csv) and [gaps](03_gaps.csv).

WEO has 200 periods beyond 2026. Use the separate [WEO index](03_weo_index.csv) to isolate future label years and staff estimates. A country cutoff is not an assurance against later historical revision.

ALFRED uses 10 distinct information dates. Counts by snapshot include repeated reference periods. Release-day probes test availability at the stated cutoff and are not interchangeable with current FRED.

## Verification and constraints

12 complete jobs returned no observations. There were 7 failed run manifests, including superseded attempts. A completed job does not guarantee gap-free coverage.

Pilot and duplicate checks are documented in the [backfill guide](../docs/BACKFILL.md). The final US snapshot uses the [cutoff amendment](03_cutoff_amendment.csv).

The [historical WEO index](03_weo_actual.csv) and [future WEO index](03_weo_future.csv) point into immutable edition records. Keep unresolved estimates outside actual-only comparisons. No prior edition file was downloaded.

The Thursday start in December 1999 belongs to the first Wednesday-ending US bank-credit week in January 2000. The daily series retain provider missing markers. India has separate legacy API responses, fixed quarterly, price and production statements, and manual RBI cells. No linked headline CPI, full NAS history, or automated RBI feed is implied.

See the [job index](03_run_index.csv), [backfill guide](../docs/BACKFILL.md) and [JSON](03_backfill_summary.json).

## Actual execution

The [restart check](03_restart_check.json) repeated the RBI repo import and all 332 jobs. It made zero new requests. Before and after, every one of the 2,804 files had the same path and content. The archive fingerprint did not change.

The plan estimated 34,573 potential calendar slots. Selected data queries and table cells accounted for 36,110 source rows before country, dimension and overlap filtering. The pilot overlapped the cross-country WDI request. This excludes discovery probes, failed attempts and unused metadata.

Stored raw content has 291 unique hashes (4,591,181 bytes) across 534 bundle-local copies. The six local RBI inputs outside the archive total 3,589 bytes. The run used 569 of 850 HTTP attempts, 9,213,062 of 50,000,000 response bytes and 48,631,797 of 150,000,000 archive bytes.

### Gaps that affect use

- Six ALFRED metadata calls returned HTTP 400 for Dec 27. Dec 26 cutoffs succeeded. The four release-day probes matched actual vintage dates. The 1,426 rows cover 250 distinct series-periods. The other 1,176 rows retain observations of the same periods at different cutoffs.
- MoSPI's annual 2012 Back CPI request failed validation. Smaller monthly queries succeeded. All 12 empty results are Back CPI years 2014-25. General covers Jan 2012-May 2013, consumer food prices Jan 2014-Dec 2025 and mining Apr 2012-Mar 2026. They are separate definitions. Two new-base CPI issues, two IIP months, six fiscal quarters and 24 RBI cells leave major history gaps.
- WDI ends in 2025. All ten countries have OECD CLI through November 2026. The October 2026 IMF edition includes 1,007 provider-classified historical rows. Korea's fiscal series start in 2012, US fiscal series and Brazil's balance in 2001. No prior WEO editions were imported.
- The 456-request estimate was exceeded because of narrower MoSPI monthly queries, format checks and superseded attempts. The final response volume stayed within 1% of the original estimate. All source and global ceilings held.

All 44 offline tests passed, including synthetic interruption, duplicate fetch, throttling, corrupt payload, invalid local input and reconciliation checks. Local checks also verified each manifest, retained hash and observation schema. Real observations were never gap-filled.

Stop at collection. Review the [gap register](03_gaps.csv) and retention rights before broadening Indian history or the vintage panel. No economic transformations, warehouse build or modelling were performed.
