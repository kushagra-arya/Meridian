# National CPI accounting

[Results and direct release links](../reports/11_inflation_decomposition.md) · [Review cells](../config/cpi_release_cells.csv) · [Hierarchies and sources](../config/cpi_baskets.yaml)

## Reproduction

Run from the repository root with the private warehouse, audited extracts and approved MoSPI supplement. The commands are offline.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.models.inflation
& $python -m meridian.models.inflation --country USA --period 2026-11-01
& $python -m meridian.models.inflation --country IND --period 2026-01-01
& $python -m unittest discover -s tests -p test_inflation.py
```

```python
from meridian.models.inflation import Inflation

engine = Inflation()
panel = engine.history("USA")
print(panel.supported_yoy, panel.supported_mom)
nov = engine.month("USA", "2026-11-01")
print(nov.reconciliation.positive, nov.reconciliation.residual_pp)
print(engine.history("IND").standalone.keys())
```

The full run verifies input hashes and produces the [monthly ledger](../reports/11_cpi_history.csv) plus a local immutable JSON bundle in `data/models/inflation/`. Each country’s typed `Panel` has a warehouse snapshot, evidence digest, version, source hierarchy, monthly records, explicit supported dates and separate standalone series. Decimal fields serialize as strings. Results are retrospective. The warehouse review date and supplemental publication vintages do not establish historical system access.

The CSV has one row per period and node. Headline rates, totals, coverage and residuals repeat within the month for lookup. Never sum these repeated fields. Use the signed `effect_pp` column only on component rows of reconciled months. A blank effect or residual means unavailable. Standalone histories remain in the separate JSON field to prevent accidental joins.

## Release evidence and scope

The [BLS release archive](https://www.bls.gov/bls/news-release/cpi.htm) and the two MoSPI statements already identified in the audit supplied the small supplemental tables reviewed for this study. The CSV contains only selected numeric cells. Each source URL or receipt ID is keyed to its country and month. The [original readiness matrix](../reports/07_data_coverage_decision.md) remains unchanged. Its blocked decision about continuous weight histories still applies. The bounded exception here uses published US effects for the listed periods.

**United States.** Use all urban consumers, U.S. city average, unadjusted 1982–84 indices. [BLS item codes](https://www.bls.gov/cpi/additional-resources/index-publication-level.htm) identify mutually exclusive food SAF1, energy SA0E and all items less food and energy SA0L1E under all items SA0. Food is narrower than the food and beverages division. No lower-level category is added again.

For each reviewed release, Table 1 supplies the current, prior-month and year-earlier levels, published changes and prior-month relative importance. The engine cross-checks all three levels for the headline, food and energy against CPIAUCNS, CPIUFDNS and CPIENGNS. It checks repeated core cells across releases. The core series is the official exclusion index in those tables. The review does not manufacture a historical core index by subtraction.

[BLS effects methodology](https://www.bls.gov/cpi/factsheets/contributions-effects.htm) defines effects in percentage points and contributions as a different relative quantity. The module’s contribution field is the published unadjusted **effect** on all items. BLS uses cost weights and bridges expenditure updates across pivot months. Table 7 already supplies this result. Table 1 relative importance is retained only as a dated composition and completeness check. It is never multiplied by the 12-month rate. Table 6 uses adjusted monthly effects and is outside this unadjusted panel. No ratios to headline growth are reported.

**India.** Use All India Combined, CPI 2024, divisions 01–11 and 13 as reported. No index is assigned to an absent division code. [MoSPI FAQ](https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf) questions 20–21 describe elementary and higher-level aggregation. Questions 37–39 document the link and weights. January uses the [provisional release](https://www.mospi.gov.in/uploads/latestReleases/latest_release_1770891893893_6b458c0a-c327-4fef-a554-41131ea67273_Press_Relase_of_CPI_for_Jan26.pdf) pages 12 and 21. November uses [Annex I, page 6](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf). Component names in the configuration are short display labels. Codes and scope control identity.

The engine checks archived codes 01, 04 and 07 against the warehouse weight ID, reference month, release, payload digest, category and run. The other nine divisions use the supplemental public statements alone. The January and November weight precisions differ. The conservative evidence windows cover their respective reference months only. Full table coverage cannot establish comparable index pairs, a weight schedule covering the whole comparison or an exact additive identity for the published national series. The reported division rates remain descriptive. No approximate weighted rates are substituted.

The API's current-basket headline is isolated from provisional statements and begins January 2025. The legacy 2012-base food index is independent of the newer food and beverages division. No calculation uses their ratio, backcasts current division weights, combines urban and rural rates, or applies a headline link to components.

## Accounting rules

- The category graph must be acyclic. Selection rejects duplicate codes, ancestors alongside descendants and incompatible national definitions. `complete` describes category and reference-weight coverage only. Use `status` and the explicit supported date list for accounting permission.
- A fixed-arithmetic helper is tested on controlled fixtures only. It requires a single known weight version covering both full endpoint months and the intervening interval. With a verified common arithmetic basket, effect in pp is `100 × (percent / 100) × (current − previous) / previous_headline`. Neither production country uses this shortcut.
- The residual is the headline rate derived from index levels minus the raw sum of effects. The BLS reconciliation tolerance is 0.002 pp. The published one-decimal rate is separately checked against the derived rate within 0.05 pp. A material residual keeps the discrepancy visible and disables rankings. Reported importance totals can differ from 100 within the sum of the cells' half-rounding units, capped at 0.1 percentage point. No scaling to force a total is applied.
- Each `Rate` carries distinct YoY and MoM fields. Exact calendar lags are 12 and one month. For Indian statement-only rows, reported YoY comes directly from the release. Consecutive changes in rates and available effects are in percentage points. Positive and negative group rankings sort separately. No headline share is computed.
- Persistence counts the current uninterrupted run of same-sign YoY rates, capped at 12 months. A missing predecessor or zero ends the run. An unavailable current rate has null duration. Short runs after gaps reflect limited history.
- The change in YoY splits into a numerator term `100 × (I[t] − I[t−1]) / I[t−12]` and a base term `100 × I[t−1] × (1 / I[t−12] − 1 / I[t−13])`. All four levels are required. This identity describes arithmetic, with no causal interpretation.

To extend coverage, review a dated official table, enter only validated cells and the matching URL, and rerun the ingestion-independent verification and tests. A newly encountered geography, methodology, index base or weight schedule needs separate evidence before it can be joined.
