# 05 · Descriptive data audit

Warehouse review date 2026-12-27. One latest eligible row per native series and reference period. WDI estimates and provisional statements retain their status in the warehouse. IMF staff estimates and projections are excluded from these distributions. FRED and ALFRED are separate routes.

174 native series. 32,821 latest rows, 1,254 explicit nulls and 191 absent interior slots. Counts differ from the raw vintage archive because duplicate snapshots are excluded here.

| Series | Unit | Valid | Null | Min | Median | Max | Latest reference end | Next scheduled |
|---|---|---:|---:|---:|---:|---:|---|---|
| fred.USA.real_gdp | billion chained USD SAAR | 107 | 0 | 13,878.147 | 17,709.671 | 24,663.360 | 2026-09-30 | [2027-01-28](https://www.bea.gov/news/schedule/next-year) |
| fred.USA.cpi_headline | index | 322 | 1 | 168.800 | 232.997 | 337.511 | 2026-11-30 | [2027-01-13](https://www.bls.gov/schedule/2027/) |
| fred.USA.unemployment | % labour force | 322 | 1 | 3.400 | 5.000 | 14.800 | 2026-11-30 | [2027-01-08](https://www.bls.gov/schedule/2027/) |
| fred.USA.industrial_production | index | 323 | 0 | 83.638 | 97.938 | 102.958 | 2026-11-30 | [2027-01-15](https://www.federalreserve.gov/releases/g17/) |
| fred.USA.wti_spot | USD/barrel | 6386 | 651 | -36.980 | 65.550 | 145.310 | 2026-12-22 | unknown |
| mospi-release.IND.real_gdp | INR crore | 6 | 0 | 6,975,107.000 | 7,543,744.000 | 8,138,585.000 | 2026-09-30 | [2027-02-26](https://www.mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf) |
| mospi-release.IND.cpi_headline | index | 2 | 0 | 104.460 | 107.445 | 110.430 | 2026-11-30 | [2027-01-12](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf) |
| mospi-release.IND.iip_overall | index | 2 | 0 | 111.600 | 118.950 | 126.300 | 2026-10-31 | [2026-12-28](https://mospi.gov.in/uploads/latestReleases/latest_release_1796034034695_65895831-21ce-48a0-91b9-d870b045084a_IIP_Press_Release_October_2026.pdf) |
| rbi.IND.repo_week_end | % | 6 | 0 | 5.250 | 5.750 | 6.000 | 2026-12-18 | unknown |

## Freshness and comparability

18 stale, 150 within the review window, 6 snapshot-only. 152 have unknown schedules. Schedules refer to the original statistical release, not guaranteed provider ingestion. India CPI may move to the next working day. No schedule date is used to assign availability.

The [series profile](05_series_eda.csv) includes last published reference end separately from the last non-null period, moments, cadence gaps, thresholds and calendar evidence. See [alert rows](05_outliers.csv). 220 jump reviews are screening flags. Negative April 2020 WTI is retained. October 2025 US CPI and unemployment have explicit missing values. The CPI gap also invalidates October 2026 YoY. No statistical break test was run.

The [Indian base inventory](05_india_bases.csv) keeps CPI 2012 and 2024, IIP 2011–12 and 2022–23, and NAS FY2022–23 separate. Food prices, mining and rebased headline totals are different concepts. The two [weight snapshots](05_weights.csv) are incomplete. No category weights were carried backward.

## Prespecified descriptive correlations

Latest-revised US pairs. GDP uses the previous quarter's last month. Monthly pairs use the indicated reference offset. Pearson correlations use complete pairs only, with no interpolation. They are descriptive, sensitive to pandemic observations and serial dependence, and do not establish causation. No feature or hyperparameter was selected from them.

| Left | Right | Offset (months) | Pairs | r |
|---|---|---:|---:|---:|
| GDP YoY | payroll YoY | -1 | 102 | 0.342 |
| GDP YoY | IP YoY | -1 | 102 | 0.647 |
| GDP YoY | effective funds | -1 | 103 | 0.066 |
| payroll YoY | IP YoY | 0 | 311 | 0.697 |
| payroll YoY | effective funds | 0 | 311 | 0.151 |
| CPI YoY | effective funds | -1 | 309 | 0.297 |
