# 04 · Warehouse quality

Snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`. Review date 2026-12-27.

**34,243 source rows, 9,100 derived rows, 0 quarantined.** The archive contained 34,243 observations. 33,842 labels and native values were independently matched against retained response bodies. MoSPI and RBI use verified parsed bundles. Their original files were excluded from retention.

The observed-only view has 31,019 records. Separate views expose 210 outlook rows and 36 unresolved in-period IMF estimates. They are excluded from observed inputs. Latest revised history is not an as-of backtest.

## Economic coverage

Counts include ALFRED vintage copies and native missing markers. A zero indicates no archived rows on that route. Outlook is a subset of WEO. Derived rows are separate.

| country_iso3 | native_rows | native_series | missing | outlook | wdi | weo | oecd | us_routes | india_routes | derived_rows |
|---|---|---|---|---|---|---|---|---|---|---|
| BRA | 658 | 13 | 1 | 21 | 208 | 127 | 323 | 0 | 0 | 0 |
| CAN | 659 | 13 | 1 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| CHN | 659 | 13 | 1 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| DEU | 659 | 13 | 1 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| FRA | 659 | 13 | 1 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| GBR | 659 | 13 | 1 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| IND | 1060 | 36 | 1 | 21 | 208 | 128 | 323 | 0 | 401 | 671 |
| JPN | 659 | 13 | 2 | 21 | 208 | 128 | 323 | 0 | 0 | 0 |
| KOR | 635 | 13 | 1 | 21 | 208 | 104 | 323 | 0 | 0 | 0 |
| USA | 27936 | 34 | 1259 | 21 | 208 | 126 | 323 | 27279 | 0 | 8429 |

### Sources

| source | series | native_rows | missing | first_start | last_start | outlook |
|---|---|---|---|---|---|---|
| alfred | 6 | 1426 | 18 | 2023-01-01 | 2026-11-01 | 0 |
| fred | 15 | 25853 | 1238 | 1999-12-30 | 2026-12-22 | 0 |
| imf | 40 | 1253 | 0 | 2000-01-01 | 2031-04-01 | 210 |
| mospi | 3 | 329 | 0 | 2012-01-01 | 2026-03-01 | 0 |
| mospi-release | 14 | 48 | 0 | 2024-04-01 | 2026-11-01 | 0 |
| oecd | 10 | 3230 | 0 | 2000-01-01 | 2026-11-01 | 0 |
| rbi | 6 | 24 | 0 | 2025-09-01 | 2026-12-12 | 0 |
| wdi | 80 | 2080 | 13 | 2000-01-01 | 2025-01-01 | 0 |

Period starts follow the source calendars. The first US credit week ends in January 2000. WEO's India label 2031 starts in April. WDI is comparable here by year label only. India's CPI Back, food and rebased indices are distinct, and NAS contains Q1 and Q2 only in three fiscal years. RBI data are sparse manual entries. No older WEO editions or complete CPI baskets were available.

## Row counts

| Parquet table or SQL view | Records |
|---|---:|
| series_registry | 239 |
| observations | 34,243 |
| derived_observations | 9,100 |
| provider_releases | 39 |
| release_vintages | 104 |
| ingestion_runs | 339 |
| retrievals | 809 |
| cpi_weights | 6 |
| source_quality | 235 |
| quarantine | 0 |
| quality_events | 532 |
| current_series | 235 |
| external_projections | 210 |
| external_estimates | 36 |
| latest_observations | 32,821 |
| series_latest | 174 |
| observed_inputs | 31,019 |
| derived_lineage | 37,367 |
| calendar_aligned_annual | 671 |

The registry key includes metadata version. Use current_series for one row per ID. Each daily mean counts reported and non-missing weekdays. Any weekday shortfall, including possible market holidays, marks a partial month. No values were filled.

| calculation | result_rows | partial_rows |
|---|---|---|
| change_pp | 905 | 0 |
| mean_observed_spot | 324 | 250 |
| mean_observed_yield | 648 | 484 |
| mom | 3601 | 0 |
| qoq | 202 | 0 |
| yoy | 3420 | 0 |

## Quality findings

The [optional coverage list](04_optional_gaps.csv) accounts for catalogue entries without native observation series. It includes three weights represented separately as release metadata.

| code | flags | series |
|---|---|---|
| adjustment_unknown | 23 | 23 |
| cadence_gap | 45 | 45 |
| catalogue_only | 18 | 18 |
| estimate_boundary | 40 | 40 |
| jump_review | 220 | 48 |
| native_missing | 24 | 24 |
| nonpositive_oil | 1 | 1 |
| partial_intervals | 3 | 3 |
| provider_footnote | 1 | 1 |
| release_metadata_change | 4 | 4 |
| short_history | 45 | 45 |
| stale | 28 | 28 |
| year_label | 80 | 80 |

**28 series flagged stale**, including derived series. Thresholds are review triggers, not verified publication schedules. Gap counts measure missing calendar slots inside the observed span. A jump is a request to review the original, not an established structural break. The April 2020 negative oil price was retained. No price logs or growth were taken from it.

Fatal checks stop publication for broken manifests, key collisions, type or unit corruption, broken lineage and forecast leakage. Semantic errors are isolated with native labels and reasons. Warnings preserve observations. An empty quarantine CSV contains headers only.

See [coverage](04_coverage.csv), [quality events](04_quality_events.csv), [quarantine counts](04_quarantine_summary.csv), [data dictionary](04_data_dictionary.json) and [schema and rules](../docs/WAREHOUSE.md).

## Official checks

Manual reference readings checked against the native series on 2026-12-27 UTC. All include a date, definition and unit. The separate [bounded API check](04_provider_check.json) records its own timestamp and snapshot.

- [fred.USA.real_gdp, 2026-07-01](https://fred.stlouisfed.org/series/GDPC1) matched 24663.360. Q3 2026 third estimate, billion chained 2017 USD SAAR, Dec 23.
- [fred.USA.cpi_headline, 2026-11-01](https://www.bls.gov/news.release/archives/cpi_12102026.htm) matched 336.040. November 2026 CPI-U all items, NSA, 1982-84 = 100, BLS Table 1, Dec 10.
- [fred.USA.cpi_food, 2026-11-01](https://www.bls.gov/news.release/archives/cpi_12102026.htm) matched 353.273. November 2026 CPI-U food, NSA, 1982-84 = 100, BLS Table 1, Dec 10.
- [fred.USA.wti_spot, 2020-04-20](https://www.eia.gov/dnav/pet/hist/rwtcd.htm) matched -36.98. Cushing WTI spot, USD/barrel, Apr 20, 2020.
- [mospi-release.IND.real_gdp, 2026-07-01](https://www.mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf#page=11) matched 8138585. FY2026-27 Q2, constant 2022-23 INR crore, Nov 30 statement 1 p11.
- [mospi-release.IND.cpi_headline, 2026-11-01](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf#page=6) matched 110.43. Nov 2026 provisional Combined CPI, 2024 = 100, Dec 14 Annex I p6.

The [example queries](04_query_checks.json) were run on a new read-only connection. Their local result rows are stored under data/warehouse/examples. See the [repeat-build check](04_rebuild.json) for byte comparison.
