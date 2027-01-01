# 05 · Model readiness and information dates

Review date **2026-12-27**. Verified snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`.

**No forecasting method has enough verified rolling origins.** The US supports latest-revised feasibility exercises with an explicit one-month reporting assumption. India's target histories remain insufficient. Direct international comparisons are limited to reported labels and edition-specific outlook display.

The [matrix](05_model_readiness.csv) contains 190 decisions covering ten economies. Counts are by method and horizon, not independent experiments. BLOCKED 154, CONDITIONAL 1, READY_PSEUDO_REALTIME 15, READY_VERIFIED 20. READY_VERIFIED applies only to the two descriptive tasks in each country. No fitting or forecast generation was performed.

## What was known

The archive includes three GDP advance levels and one November headline CPI release-day level. For Q3 2026 US GDP, the [BEA schedule](https://www.bea.gov/news/schedule/full) identifies Oct 29 as the advance date. The strict query returns no Q3 value on Oct 28. It then returns the following observed ALFRED levels, in billions of chained 2017 USD at a seasonally adjusted annual rate.

| Information cutoff | Last provider vintage in response | Q3 GDP |
|---|---|---:|
| 2026-10-29 | 2026-10-29 | 24,611.077 |
| 2026-11-30 | 2026-11-25 | 24,665.201 |
| 2026-12-26 | 2026-12-23 | 24,663.360 |

[Evidence](05_asof_checks.json) records 87 observed differences across archived cuts. These are changes between sampled values, not a count of every provider revision. No local latest-revised US GDP values were verifiable on 2020-09-30. The separate pseudo path exposes 82 current-history quarters through 2020-06-30 using the reporting assumption.

| Cutoff | Strict observations | Estimates | External outlook |
|---|---:|---:|---:|
| 2026-07-31 | 225 | 0 | 0 |
| 2026-10-12 | 238 | 0 | 0 |
| 2026-10-13 | 1,245 | 36 | 210 |
| 2026-12-26 | 1,326 | 36 | 210 |
| 2026-12-27 | 31,047 | 556 | 210 |

Counts are non-null, by provider and period. Observations include identified provisional releases. The Dec 27 increase is driven by first local retrieval, not a retroactive history of releases. FRED and ALFRED can refer to the same economic period. Select one route per analysis.

## US evaluation windows

| Method | Horizon | Usable periods | Longest run | Pseudo origins | Last origin | Last target starts | Decision |
|---|---|---:|---:|---:|---|---|---|
| gdp_nowcast | M1 | 102 | 102 | 42 | 2026-07-31 | 2026-07-01 | READY_PSEUDO_REALTIME |
| gdp_nowcast | M2 | 103 | 103 | 43 | 2026-08-31 | 2026-07-01 | READY_PSEUDO_REALTIME |
| gdp_nowcast | M3 | 103 | 103 | 43 | 2026-09-30 | 2026-07-01 | READY_PSEUDO_REALTIME |
| cpi_forecast | 1M | 309 | 297 | 177 | 2025-10-31 | 2025-11-01 | READY_PSEUDO_REALTIME |
| cpi_forecast | 3M | 309 | 297 | 177 | 2025-10-31 | 2026-01-01 | READY_PSEUDO_REALTIME |
| cpi_forecast | 6M | 309 | 297 | 177 | 2025-10-31 | 2026-04-01 | READY_PSEUDO_REALTIME |
| industrial_production | 1M | 311 | 311 | 214 | 2026-10-31 | 2026-11-01 | READY_PSEUDO_REALTIME |
| industrial_production | 3M | 311 | 311 | 212 | 2026-08-31 | 2026-11-01 | READY_PSEUDO_REALTIME |
| industrial_production | 6M | 311 | 311 | 209 | 2026-05-31 | 2026-11-01 | READY_PSEUDO_REALTIME |
| unemployment | 1M | 322 | 309 | 213 | 2025-10-31 | 2025-11-01 | READY_PSEUDO_REALTIME |
| unemployment | 3M | 322 | 309 | 213 | 2025-10-31 | 2026-01-01 | READY_PSEUDO_REALTIME |
| unemployment | 6M | 322 | 309 | 213 | 2025-10-31 | 2026-04-01 | READY_PSEUDO_REALTIME |
| regimes | retrospective | 103 | 103 | 23 | 2026-10-31 | 2026-07-01 | READY_PSEUDO_REALTIME |
| break_gdp | retrospective | 103 | 103 | 55 | 2026-10-31 | 2026-07-01 | READY_PSEUDO_REALTIME |
| break_cpi | retrospective | 309 | 297 | 201 | 2025-10-31 | 2025-09-01 | READY_PSEUDO_REALTIME |
| cpi_contributions | retrospective | 0 | 0 | 0 | — | — | BLOCKED |
| scenarios | 1Q | 102 | 102 | 22 | 2026-07-31 | 2026-07-01 | CONDITIONAL |

The same GDP quarter can appear in M1, M2 and M3. The first M1 lacks a lagged payroll YoY pair. Each row counts a separate information window, so the counts must not be added to inflate effective history. The six [panel cutoffs](05_gdp_information_sets.csv) contain only 10–11 prior same-cutoff growth quarters. Q3 has a later advance level but no matching year-earlier denominator at the advance cutoff. Q4 has no scored advance print here. Monthly CPI and unemployment lack October 2025. CPI YoY also loses October 2026. The required 12 recent consecutive inputs explain the earlier last eligible origins for these targets. Conditional scenario dates are diagnostic alignments only.

## India and comparison countries

| India method | Original non-null | Valid target transform | Aligned usable | Longest run | Decision |
|---|---:|---:|---:|---:|---|
| gdp_nowcast | 6 | 4 | 0 | 0 | BLOCKED |
| cpi_forecast | 2 | 0 | 0 | 0 | BLOCKED |
| industrial_production | 2 | 1 | 1 | 1 | BLOCKED |
| unemployment | 0 | 0 | 0 | 0 | BLOCKED |
| regimes | 6 | 4 | 0 | 0 | BLOCKED |
| break_gdp | 6 | 4 | 4 | 2 | BLOCKED |
| break_cpi | 2 | 0 | 0 | 0 | BLOCKED |
| cpi_contributions | 2 | 0 | 0 | 0 | BLOCKED |
| scenarios | 6 | 4 | 0 | 0 | BLOCKED |

India has six Q1/Q2 GDP levels across three fiscal years. Four YoY observations form two two-quarter runs. The approved food CPI and mining histories cannot stand in for headline CPI or total production. The current-base headline has only two nonadjacent months. Three Indian divisions cover 63.214% in January 2026, 63.210% in November 2026. The remaining basket cannot be inferred. US food and energy lack a complete dated importance panel. Component indices can be described separately. Exact contributions are blocked for both.

The other eight countries have annual comparison data and monthly OECD leading indicators, without an audited national quarterly GDP, monthly headline CPI, industrial production or unemployment target. They are blocked for those methods.

All eight WDI measures have a common non-empty annual label in 25 years (2000–2024). Interpret them as provider labels, not synchronized national periods. WDI contains modelled estimates. The October 2026 WEO release has explicit 2026 and 2027 GDP projections, including India's April–March fiscal periods. Only one edition exists. No historical forecast accuracy or direct quarterly comparison is supported.

## Decision and scope

No approval is needed to reproduce the audit. Expanding the ALFRED panel, acquiring Indian linked histories, adding component weights or importing older WEO editions requires a separate collection decision. Approving pseudo-real-time exercises would authorize only a latest-revised benchmark under stated assumptions. No modelling or schedule was started.

See [minimums, dependencies and baselines](../docs/POINT_IN_TIME.md), [EDA](05_eda.md), [machine-readable evidence](05_model_readiness.json), [candidate origins](05_origins.csv), [coverage by vintage](05_coverage_by_vintage.csv) and [verified manifest](05_verified_manifest.json).
