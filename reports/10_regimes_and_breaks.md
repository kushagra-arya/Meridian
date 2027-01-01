# 10 · Regimes and structural breaks

**US 2026 Q3 — inflationary slowdown.** This is the latest complete GDP quarter visible on 2026-12-27. Real GDP grew 2.28% YoY and quarter-end headline CPI rose 3.74% YoY. Their two-quarter average growth rates moved -0.18 and +0.24 percentage points respectively. The label describes changes in growth rates. Positive output growth can coexist with a slowdown.

## Quarterly US states

BEA real GDP (GDPC1, chained 2017 USD SAAR) and BLS headline CPI (CPIAUCNS, NSA, 1982–84 base) come through FRED. Use quarter-end CPI with that quarter's GDP. Each YoY ratio uses exact earlier periods in the same definition. No GDP value is assigned to earlier months. Classification starts after two warm-up quarters. Both inputs were known locally by 2026-12-27T02:04:19.336675+00:00 for the latest state. The open quarter has no result.

The training period runs from 2001-07-01 to 2021-04-01. The 21 later quarters run from 2021-07-01 to 2026-07-01. Historical forward diagnostics use current revisions under the readiness study's assumed one-month delay. The archive cannot establish the historical classifications as issued in real time.

| Rule | Full history | Forward window |
|---|---:|---:|
| disinflationary expansion | 16 | 2 |
| disinflationary slowdown | 17 | 4 |
| inflationary expansion | 15 | 3 |
| inflationary slowdown | 20 | 4 |
| near threshold | 33 | 8 |

Use the change in the trailing two-quarter average of each YoY series. A change within ±0.10 pp on either axis is near threshold. Missing lags leave a gap. In the forward window 47.6% of labels match the previous quarter. One-quarter and four-quarter windows agree with the primary rule on 28.6% and 42.9% of quarters respectively. Labels are sensitive to smoothing.

[Consecutive intervals](10_regime_intervals.csv) and [transition counts and probabilities](10_regime_transitions.csv) use adjacent quarters only. Probabilities divide each outgoing count by all observed exits and self-transitions from that state.

## Gaussian mixtures

The first 80 complete pairs determine clipping bounds (5th and 95th percentiles), means, scales and diagonal Gaussian mixtures. Each count uses three seeds and four starts per seed. Require convergence, at least 10% training prevalence per state, minimum cross-seed adjusted Rand index (ARI) of 0.75 and a BIC reduction of six versus a single component.

| Components | BIC | Min share | Min seed ARI | Converged | Support screen |
|---|---:|---:|---:|---|---|
| 1 | 471.60 | 100.0% | — | True | True |
| 2 | 451.45 | 6.2% | 0.408 | True | False |
| 3 | 458.65 | 6.2% | 0.907 | True | False |
| 4 | 473.18 | 6.2% | 1.000 | True | False |

**No multi-state model qualified.** The economic rule is the only issued classification. No model probabilities or fitted-state transition estimates are published.

The rejected 2-component alternative had training counts [75, 5] and forward counts [20, 1]. Its centroids in growth and inflation changes were (-0.05, -0.04), (+1.66, +0.67) pp. The smaller group has too little support for an economic label. Across 21 expanding fits using only prior quarters, median shared-history ARI against the frozen fit was 0.695, with a minimum of 0.310.

Unsupervised states have no official ground truth. A fitted membership probability would describe similarity to a statistical component. It cannot measure recession risk. No event labels enter fitting.

## Retrospective break screening

Ruptures PELT minimizes squared deviations from segment means on two separate unit-variance channels. The first uses raw YoY rates. The second uses absolute first differences of YoY rates as a variability proxy. Standard deviations of signed steps are reported separately for corroboration. Positive changes indicate greater average step size. Neither channel establishes a cause.

Minimum spans for screening are 56 quarters for GDP and 108 months for CPI. Every fitted segment requires 12 quarters or 24 months respectively. Penalties are 1.5, 3 and 6 times log of the channel length. A primary boundary is stable only with a match at all penalties and after separately clipping the outer 2% of each tail, within one quarter or three months. Overlapping annual changes create serial dependence. Sensitivity checks do not provide statistical significance.

| Target | Continuous span | n | Lag 1 YoY correlation | Candidate counts at low / primary / high |
|---|---|---:|---:|---|
| usa_gdp | 2001-01 to 2026-07 | 103 | 0.598 | 4 / 2 / 0 |
| usa_cpi | 2001-01 to 2025-09 | 297 | 0.966 | 9 / 3 / 2 |
| usa_cpi | 2025-11 to 2026-09 | 11 | — | Too short |
| usa_cpi | 2026-11 to 2026-11 | 1 | — | Too short |
| ind_cpi | 2014-01 to 2024-12 | 132 | 0.854 | 2 / 2 / 2 |
| ind_cpi | 2026-01 to 2026-11 | 11 | — | Too short |

### Primary boundaries

Dates mark the first period in the new segment. Mean rows show average YoY percent. Variability rows show average absolute changes in percentage points. Step SD measures dispersion of signed changes. Adjacent difference segments share the boundary level, with no repeated change.

| Target | Start | Channel | Before | After | Step SD before / after | Penalty | Sensitivity |
|---|---|---|---:|---:|---:|---:|---|
| usa_gdp | 2020-01-01 | variability | 0.61 | 3.59 | 0.83 / 5.21 | 13.87 | sensitive |
| usa_gdp | 2023-01-01 | variability | 3.59 | 0.40 | 5.21 / 0.47 | 13.87 | sensitive |
| usa_cpi | 2008-11-01 | mean | 2.88 | 1.56 | 0.47 / 0.41 | 17.08 | sensitive |
| usa_cpi | 2021-05-01 | mean | 1.56 | 6.87 | 0.41 / 0.48 | 17.08 | stable |
| usa_cpi | 2023-05-01 | mean | 6.87 | 3.00 | 0.48 / 0.31 | 17.08 | stable |
| ind_cpi | 2016-09-01 | mean | 5.71 | 3.55 | 0.74 / 0.53 | 14.65 | stable |
| ind_cpi | 2019-11-01 | mean | 3.55 | 5.84 | 0.53 / 0.89 | 14.65 | stable |

### Rolling baseline

Largest absolute difference between two adjacent minimum-length windows in each eligible run. The second window must be complete.

- usa_gdp mean -3.52 pp at 2007-01-01 (window through 2009-10-01), SD -4.34 pp at 2023-04-01 (through 2026-01-01).
- usa_cpi mean +5.28 pp at 2021-04-01 (window through 2023-03-01), SD +2.32 pp at 2020-04-01 (through 2022-03-01).
- ind_cpi mean +2.31 pp at 2019-09-01 (window through 2021-08-01), SD +1.07 pp at 2018-11-01 (through 2020-10-01).

[All penalties and before/after summaries](10_break_records.csv) include sensitive boundaries. These offline results use observations on both sides and can move with new data. They are retrospective even with a cutoff. No historical alerts are inferred.

## Coverage limits

- **India CPI** uses MoSPI All India Combined on the official 2024 link. The [documented basket transition](https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf) begins 2025-01-01. All twelve 2025 cross-basket rates are excluded. Eleven current-basket changes are insufficient. Only January 2014 through December 2024 qualifies for descriptive screening.
- **US CPI** is missing October 2025 and October 2026 YoY. The gaps interrupt segmentation but leave quarter-end inflation intact.
- **India GDP** has 14 YoY quarters versus 56 required for breaks and 96 for regimes. The other eight countries lack approved paired national histories. [Coverage evidence](07_data_coverage_decision.md) governs these exclusions.

## Reproduction

Run `python -m meridian.models.structure` at the repository root. [Commands and data contract](../docs/ECONOMIC_STRUCTURE.md). The immutable local bundle is `data/models/structure/5673124d9085d9682c826df2b5add5f498dde0244ada25c83e2e07ae007940c1.json`.

- Version `structure-v1`
- Warehouse `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd`
- Study `5673124d9085d9682c826df2b5add5f498dde0244ada25c83e2e07ae007940c1`
