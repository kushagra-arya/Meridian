# Inflation coverage and chart gaps

The model and warehouse snapshot remain pinned to the reviewed 27 December 2026 generation. Inflation Lab now presents a separately checksummed, latest-revised descriptive supplement. It carries the source, dataset and series keys, retrieval dates, exact reference periods and source response digests. It is excluded from model training and vintage replay.

## Backfill completed

| Economy | Headline CPI shown in Inflation Lab | Monthly component history added | Contribution accounting |
|---|---|---|---|
| United States | BLS via FRED | Existing food and energy rates | 10 reconciled BLS releases |
| India | Existing MoSPI linked monthly headline | 12 MoSPI divisions, January–November 2026. 131 eligible YoY points and one conflicting value excluded | Descriptive division rates and reference-month weights only |
| Canada, France and Japan | OECD COICOP 2018, 71 months each | Food and non-alcoholic beverages, 71 months each | No reviewed contribution panel |
| China, Germany, United Kingdom and South Korea | OECD COICOP 1999, 71 months each | Food and non-alcoholic beverages, 71 months each | No reviewed contribution panel |
| Brazil | OECD COICOP 1999, 71 months | The selected OECD food key returned no rows | No reviewed contribution panel |

The OECD window is January 2021–November 2026. All 15 series displayed in that window have 71 observations each. Canada, France and Japan use the more complete 2018 classification flow. The two OECD classifications are displayed separately. MoSPI serves detailed items and aggregates through the same response. The backfill selects the exact All India Combined division rows and checks all 12 November rates against the official release table. See the [OECD 1999 dataset](https://data-explorer.oecd.org/vis?df%5Bag%5D=OECD.SDD.TPS&df%5Bid%5D=DSD_PRICES%40DF_PRICES_ALL&df%5Bvs%5D=1.0) and [OECD 2018 dataset](https://data-explorer.oecd.org/vis?df%5Bag%5D=OECD.SDD.TPS&df%5Bid%5D=DSD_PRICES_COICOP2018%40DF_PRICES_C2018_ALL&df%5Bvs%5D=1.0). See the [MoSPI API contract](https://github.com/nso-india/esankhyiki-mcp/blob/main/swagger/swagger_user_cpi.yaml) and [November release reconciliation](11_inflation_decomposition.md).

## Remaining gaps and the sources needed

| Gap | Verified reason and next data requirement |
|---|---|
| US October 2025 CPI levels and October 2026 YoY | BLS did not collect October 2025 CPI during the lapse in appropriations. Most October 2025 indexes have no official observation and cannot supply a year-earlier comparison. FRED headline, food and energy each have the same missing level and two unavailable YoY points. |
| US October 2025 unemployment | The BLS household survey was also not collected for the October 2025 reference period. The payroll establishment survey is a different measure. |
| India November 2026 Education services | The API reports 3.86% against 4.28% in the release table. Both publish index level 109.27. The trend leaves the rate unplotted, records both versions and retains 4.28% in the release table. Older division histories need an evidenced comparable 2024-base prior year or an official link. |
| India and international contribution charts | Price changes do not establish each component's contribution. Each basket needs a compatible official effects series or a validated contribution method with full-period weights, prior indices and a reconciliation. India's reference-month weights are insufficient. |
| Brazil food CPI | The checked OECD food key returned no usable rows for 2021–2026. The matching FRED mirror ends in July 2019. A separately verified current national table or another published OECD key is needed for the same definition. [FRED series BRACP010000GYM](https://fred.stlouisfed.org/series/BRACP010000GYM) |
| World Bank comparison blanks | A 28 December 2026 source check returned HTTP 200 and null for all 13 missing 2025 rows. These are US annual CPI inflation, Japan and US trade share, and life expectancy for all ten countries. Monthly OECD CPI uses a different frequency and is kept in Inflation Lab. |
| India RBI charts | Reviewed extracts contain only six repo observations, three NEER observations and six rows each for exports and imports. The approved workflow requires dated WSS or Bulletin tables and an audited import per range. An automated DBIE endpoint has not been verified. |
| Other chart and model gaps | The archived OECD leading indicator has 323 observations per country with no internal monthly gaps. Reviewed US monthly payroll, industrial production and the effective funds rate also have 323 observations each with no internal gaps. Daily Treasury and oil series retain provider nulls. Quarterly activity, forecast output dates and approved scenario horizons have their own cadences. Extra monthly CPI rows do not establish enough eligible history or publication vintages for a new model. |

Official US notices document these gaps in [CPI](https://www.bls.gov/cpi/notices/2026/12m-changes-202610.htm) and the [household survey](https://www.bls.gov/cps/methods/2025-federal-government-shutdown-impact-cps.htm). The [data observatory inventory](04_coverage.csv) records per-series ranges, missing slots and stale flags, and the [country coverage decision](07_data_coverage_decision.md) records model eligibility. [RBI import and refresh procedure](REFRESH.md)

World Bank checks used source 2 and date 2025 with per_page=20. Provider response digests are `d3c17ae630a6db2b13362718e1a7a942f48547f849bf53f4ff9449ee82aff663` for FP.CPI.TOTL.ZG, `7be542dfe28c2a7a03bb15b2c3550e885189547dba9cb57ee97b72979b9778b5` for NE.TRD.GNFS.ZS and `d969499dbaeb1abc5da05e45709d98661b183edabdfc121b1c58e0416dae5576` for SP.DYN.LE00.IN. [World Bank indicator API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation)

## Reproduce

Run `python scripts/collect_inflation_history.py` from the repository root with the local Python environment to repeat the bounded 13-request supplement collection. The collector verifies the provider dimensions and publishes private data under `data/coverage/inflation/` after validation. No interpolation or synthetic points are introduced. Series eligibility from the reviewed warehouse remains independent of the supplement. The API reads the current checksum pointer through `GET /api/v1/inflation/history?country=DEU`. Restart or reload the local workspace to pick up a new generation.
