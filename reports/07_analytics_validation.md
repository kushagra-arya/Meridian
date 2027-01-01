# 07 · Analytics validation

Verified snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd` reviewed 2026-12-27. All results use the local archive. No provider requests were made.

| Inventory | Native IDs | Derived IDs | Latest rows by period | Null | Partial |
|---|---:|---:|---:|---:|---:|
| Warehouse | 174 | 61 | 40,129 | 1,254 | 734 |
| MoSPI supplement | 3 | 6 | 653 | 0 | 0 |

34 series exceed the review threshold using the last complete numeric period (FRED 4, IMF 6, MOSPI 9, RBI 2, WDI 13). Partial months and newer estimates in the IMF outlook cannot reset this clock. The inventory retains WDI estimates and explicit nulls. It excludes IMF staff and forward estimates and projections. ALFRED exact supplemental panels are separate.

## US and India readings

| Source and series | Reference period | Level | Prior year | YoY | Availability |
|---|---|---:|---:|---:|---|
| FRED / BLS CPIAUCNS, NSA index | Nov 2026 | 336.040 | 324.122 | +3.68% | local_first_seen |
| FRED / BEA GDPC1, bn chained 2017 USD SAAR | 2026 Q3 | 24,663.360 | 24,112.966 | +2.28% | local_first_seen |
| MoSPI Combined CPI, 2024 = 100 | November 2026 | 110.430 | 104.010 | +6.17% | local_first_seen |
| MoSPI real GDP, 2022-23 INR crore | FY2026-27 Q2 | 8,138,585.000 | 7,541,258.000 | +7.92% | local_first_seen |
| MoSPI total IIP, 2022-23 = 100 | October 2026 | 126.300 | 111.600 | +13.17% | local_first_seen |

Annual changes compare corresponding quarters or months. US GDP growth is a ratio of SAAR levels. India’s July–September quarter is fiscal Q2. The MoSPI archives are latest-revised, with an official CPI basket link at January 2025. Source levels were checked before display rounding.

The US unemployment rate was 4.0% in November 2026 (-0.1 percentage points from October 2026, BLS UNRATE via FRED, monthly SA). The sample SD of its 58 valid monthly changes over the last 60 months was 0.11 percentage points.

The RBI weekly extract records a 6.00% repo rate for the week ending 2026-12-18 (WSS 5:2026-12-25). This is a sparse manual series.

## International comparisons

| Annual measure | Provider | 2024 | 2025 | Missing or outside historical scope in 2025 |
|---|---|---:|---:|---|
| real_gdp_growth | WDI | 10/10 | 10/10 | None |
| cpi_inflation | WDI | 10/10 | 9/10 | USA |
| unemployment_ilo | WDI | 10/10 | 10/10 | None |
| real_gdp_per_capita | WDI | 10/10 | 10/10 | None |
| current_account_share | WDI | 10/10 | 10/10 | None |
| trade_share | WDI | 10/10 | 8/10 | USA, JPN |
| population | WDI | 10/10 | 10/10 | None |
| life_expectancy_at_birth | WDI | 10/10 | 0/10 | IND, USA, CHN, JPN, DEU, GBR, FRA, CAN, BRA, KOR |
| general_gov_gross_debt | IMF | 10/10 | 7/10 | IND, JPN, KOR |
| general_gov_net_lending | IMF | 10/10 | 7/10 | IND, JPN, KOR |

WDI uses national year labels. Unemployment and population are flagged estimates. Only historical WEO fiscal values qualify. India’s April–March fiscal year has a separate panel. No cross-calendar rankings.

| WDI year label 2025 | Real GDP growth (%) | CPI inflation (%) | Trade (% GDP) |
|---|---:|---:|---:|
| IND | 7.82 | 2.40 | 46.67 |
| USA | 2.16 | — | — |
| CHN | 4.96 | 0.06 | 37.96 |
| JPN | 1.19 | 3.17 | — |
| DEU | 0.23 | 2.17 | 77.97 |
| GBR | 1.31 | 3.88 | 61.28 |
| FRA | 0.80 | 0.94 | 67.97 |
| CAN | 1.85 | 2.07 | 63.52 |
| BRA | 2.29 | 5.02 | 35.29 |
| KOR | 1.14 | 2.12 | 86.51 |

In the 9-economy January–December WEO panel for 2024, JPN had the highest general government gross debt ratio (213.59% of GDP). India is outside that calendar group.

The annual WDI heatmap has 37/40 usable 2025 cells. Each cell standardizes one country’s indicator over 2016–2025 with at least eight valid years. Inflation rankings are withheld because national reporting months are unverified.

## Vintage and edition checks

| ALFRED information day | US 2026 Q3 real GDP, bn chained 2017 USD SAAR |
|---|---:|
| 2026-10-28 | Unavailable |
| 2026-10-29 | 24611.077 |
| 2026-11-30 | 24665.201 |
| 2026-12-26 | 24663.36 |

The separately verified October 29 panel gives 2.07% YoY. The isolated canonical release-day print has no same-cut denominator. The March 2022 panel uses chained 2012 dollars.

IMF WEO edition `IMF.RES:WEO@2026-10-13T02:00:00Z` projects 2.29% annual US real GDP growth for 2027. The archive has 1,007 historical rows, 36 staff estimates, 20 confirmed IMF projections and 190 forward estimates with an unresolved projection boundary. One edition is available for this target. Forecast revisions require a second edition. No quarterly matching.

## Descriptive checks

US monthly NSA CPI YoY, Dec 2021 through Nov 2026 (58/60 valid, minimum 48), averaged 4.34% with sample SD 2.12 percentage points. The final reading had a percentile rank of 61.2.

The trailing Pearson correlation of US SA payroll YoY one month earlier with NSA CPI YoY was 0.920 over 58 exact pairs in that window. Both use FRED / BLS latest revisions. This measures association only.

Using January 2020 = 100, BLS headline and food CPI via FRED reached 130.26 and 135.32 in November 2026. These are relative index paths, without contribution weights.

## Reproduction and evidence

Run `python -m meridian.analytics validate` from the repository root. The command checks the input fingerprints, Parquet schemas, DuckDB checks and snapshot-bound supplements before replacing this report. Display precision does not affect source values.

Reconciliation matched both US level pairs, the available ALFRED prints, German WDI inflation and a WEO projection against retained response bodies and parsed runs. The RBI check used the checksum-verified parsed extract. India’s six level cells matched the selected MoSPI source fields and receipt hashes. All five YoY calculations matched an independent difference-over-prior calculation within 1e-18 percentage points.

[Methods](../docs/ANALYTICS_METHODS.md) · [Quality](04_data_quality.md) · [Cutoff evidence](05_model_readiness.md) · [Supplement](07_data_coverage_decision.md)
