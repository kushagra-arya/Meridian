# 11 · Inflation decomposition

**US CPI-U has 10 reconciled 12-month releases. India has descriptive component rates only. Neither basket supports monthly attribution here.** This study supplements the [earlier readiness decision](07_data_coverage_decision.md) with dated official observations. It does not promote the historical warehouse to a complete weight archive.

## US city average, all urban consumers

The [BLS method](https://www.bls.gov/cpi/factsheets/contributions-effects.htm) distinguishes percentage-point effects from shares of headline inflation. We use the unadjusted 12-month effects printed in Table 7. They already incorporate the provider’s treatment of weight changes. Table 1 supplies the unadjusted component indices on the 1982–84 base. Table 6 monthly effects are seasonally adjusted and excluded.

[All items](https://www.bls.gov/cpi/additional-resources/index-publication-level.htm) (SA0) splits into food (SAF1), energy (SA0E) and the official all-items-less-food-and-energy index (SA0L1E). No child rows enter the sum. Core is an official BLS aggregate. MERIDIAN constructs no custom core index.

### Supported 12-month accounting periods

Each linked release is one complete period. Headline is recalculated from FRED / BLS CPIAUCNS levels. The next column is the rounded BLS rate. Effects, their sum and the signed residual are in percentage points. Importance totals are percentages for the preceding month. Unrounded shares are unavailable.

| Month | Headline % | BLS % | Food | Energy | Core | Sum | Residual | Importance % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [2026-01](https://www.bls.gov/news.release/archives/cpi_02132026.htm) | 2.3864 | 2.4 | +0.393 | -0.010 | +2.003 | 2.386 | +0.000431 | 100.000 |
| [2026-02](https://www.bls.gov/news.release/archives/cpi_03112026.htm) | 2.4141 | 2.4 | +0.417 | +0.032 | +1.965 | 2.414 | +0.000113 | 100.000 |
| [2026-03](https://www.bls.gov/news.release/archives/cpi_04102026.htm) | 3.2564 | 3.3 | +0.366 | +0.816 | +2.075 | 3.257 | -0.000580 | 100.000 |
| [2026-04](https://www.bls.gov/news.release/archives/cpi_05122026.htm) | 3.8108 | 3.8 | +0.434 | +1.180 | +2.197 | 3.811 | -0.000155 | 100.001 |
| [2026-05](https://www.bls.gov/news.release/archives/cpi_06102026.htm) | 4.2487 | 4.2 | +0.420 | +1.552 | +2.277 | 4.249 | -0.000326 | 100.000 |
| [2026-06](https://www.bls.gov/news.release/archives/cpi_07142026.htm) | 3.5314 | 3.5 | +0.410 | +1.051 | +2.070 | 3.531 | +0.000425 | 100.000 |
| [2026-07](https://www.bls.gov/news.release/archives/cpi_08122026.htm) | 3.3648 | 3.4 | +0.405 | +0.982 | +1.978 | 3.365 | -0.000175 | 100.001 |
| [2026-08](https://www.bls.gov/news.release/archives/cpi_09112026.htm) | 3.3965 | 3.4 | +0.364 | +1.080 | +1.953 | 3.397 | -0.000452 | 100.001 |
| [2026-09](https://www.bls.gov/news.release/archives/cpi_10142026.htm) | 3.7377 | 3.7 | +0.338 | +1.353 | +2.046 | 3.737 | +0.000685 | 100.000 |
| [2026-11](https://www.bls.gov/news.release/archives/cpi_12102026.htm) | 3.6770 | 3.7 | +0.460 | +0.910 | +2.307 | 3.677 | +0.000011 | 100.001 |

Across reconciled releases the largest absolute discrepancy is 0.000685 pp. Three effects rounded to 0.001 pp allow about 0.0015 pp of combined rounding. The 0.002 pp review limit also allows small index rounding. Raw weights and residuals are never renormalized. A larger discrepancy disables reconciled status and contributor ranking.

October 2025 is missing from all three warehouse series. This also prevents computing October 2026 YoY. Earlier months without verified effect tables retain descriptive rates only. The [calculation handbook](https://www.bls.gov/opub/hom/cpi/calculation.htm) explains the aggregation weights. A single month’s relative importance cannot reconstruct a year spanning a pivot.

### Component detail

| Latest reviewed release | YoY % | MoM % | Effect pp | Same-sign YoY run, capped at 12 |
|---|---:|---:|---:|---:|
| Food | 3.381 | 0.259 | +0.460 | 1 |
| Energy | 13.922 | -6.337 | +0.910 | 1 |
| All items less food and energy | 2.888 | 0.014 | +2.307 | 1 |

In November 2026, All items less food and energy recorded the largest positive effect.
In January, Energy contributed -0.010 pp.


From August to September 2026 the headline rate changed +0.341 pp. The numerator movement accounted for +0.603 pp holding September’s comparison base fixed. Moving from the August to September year-earlier denominator accounted for -0.262 pp holding the August current level fixed. These are arithmetic changes. November has no adjacent YoY comparison because October is missing.

| US series | Numeric levels | Valid YoY | Valid MoM |
|---|---:|---:|---:|
| SA0 | 322 | 309 | 320 |
| SAF1 | 322 | 309 | 320 |
| SA0E | 322 | 309 | 320 |

## India · All India Combined

**contributions_unavailable** for every period. [MoSPI’s CPI 2024 FAQ](https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf) describes Jevons elementary aggregation and Young/modified Laspeyres higher-level aggregation. The two provisional Annex I statements give Combined indices and directly published inflation for all 12 divisions. They lack matched prior-year division levels and verified full-interval coefficients in this archive. No prior level was inferred from a rounded rate.

| Provisional release | Headline index | Published YoY % | Warehouse divisions | Warehouse weight % | Reviewed table % |
|---|---:|---:|---:|---:|---:|
| [2026-01](https://www.mospi.gov.in/uploads/latestReleases/latest_release_1770891893893_6b458c0a-c327-4fef-a554-41131ea67273_Press_Relase_of_CPI_for_Jan26.pdf) | 104.46 | 2.75 | 3/12 | 63.214 | 99.999 |
| [2026-11](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf) | 110.43 | 6.17 | 3/12 | 63.21 | 100.00 |

The January weight reference is FAQ 39 on page 21 of the January release. November uses the rounded division weights on page 6. The supplemental totals extend the three warehouse divisions only for those specific months. A complete reference table does not establish contribution eligibility.

| Division | January YoY % | November YoY % | Difference pp, ten months apart |
|---|---:|---:|---:|
| 01 · Food and beverages | 2.11 | 8.64 | +6.53 |
| 02 · Tobacco and intoxicants | 2.86 | 5.15 | +2.29 |
| 03 · Clothing and footwear | 2.98 | 5.70 | +2.72 |
| 04 · Housing and utilities including fuels | 1.53 | 3.22 | +1.69 |
| 05 · Furnishings and household maintenance | 1.45 | 4.60 | +3.15 |
| 06 · Health | 2.19 | 2.47 | +0.28 |
| 07 · Transport | 0.09 | 5.98 | +5.89 |
| 08 · Information and communication | 0.16 | 3.42 | +3.26 |
| 09 · Recreation sport and culture | 2.06 | 2.98 | +0.92 |
| 10 · Education services | 3.35 | 4.28 | +0.93 |
| 11 · Restaurants and accommodation | 2.87 | 10.73 | +7.86 |
| 13 · Personal care and other services | 19.02 | 6.87 | -12.15 |

**Vintage check.** January’s provisional headline 104.46 (2.75%) differs from the later [MoSPI series](https://api.mospi.gov.in/api/cpi/getCPIData) at 104.45 (2.74%). The two vintages remain separate. November’s revised-history calculation is 6.1725% versus the provisional published 6.17%.

The standalone current headline starts January 2025. The [2012-base CFPI](https://api.mospi.gov.in/api/cpi/getCPIIndex) has 144 monthly levels and 132 YoY rates. Its dates do not overlap the archived 2012-base general series. CFPI is separate from division 01. No rural/urban mixing, non-food residual index or custom core is produced.

## Checks and reproduction

US Table 1 current, previous-month and year-earlier levels match the national warehouse headline, food and energy rows for all 10 releases. For India, eight statement levels and six warehouse weights match the [original receipts](audit_evidence.json) and their archived release identities. Supplemental table observations are bounded public-source transcriptions. This is a retrospective study.

Run `python -m meridian.models.inflation` from the repository root. [Methods](../docs/INFLATION_DECOMPOSITION.md) · [Component ledger](11_cpi_history.csv) · [Source cells](../config/cpi_release_cells.csv)

- Snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`, reviewed 2026-12-27
- Version `cpi-v1`, evidence `e1072dbfc57f50092a137392759d16584de5cee0b948bacb2b5129c713c7a1ca`
- Typed results including standalone histories `data/models/inflation/7a5cddb0ee5c414f3aacecefca590ac3d8f972255d6afa61768a6ea80242ad6b.json`
