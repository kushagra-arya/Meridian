# MERIDIAN economic analytics

The [validation note](../reports/07_analytics_validation.md) contains attributed readings, ten-country tables, historical cutoff checks and the archive reconciliation. This package is read-only. Validation writes the note atomically after checking its evidence. No network, credentials or additional dependencies are needed.

## Run locally

From the repository root on Windows with the existing Python 3.12 environment and private archive, run the following commands.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m meridian.analytics series USA fred.USA.cpi_headline --frequency M --transformation yoy --start 2026-11-01 --end 2026-11-01 --limit 1
& $python -m meridian.analytics series USA alfred.USA.real_gdp --as-of 2026-10-29 --start 2026-07-01 --limit 1
& $python -m meridian.analytics validate
& $python -m unittest discover -s tests
```

The same module commands work with `python` on an activated environment. The report reproduces the December 2026 study, including fixed reference dates. Its evidence checks require the reviewed [coverage supplement](../reports/07_data_coverage_decision.md) and campaign files. A new study period needs new reference checks.

## Python interface

```python
from meridian.analytics import Research, base100, rolling, rolling_correlation, summarize

db = Research()
print(db.snapshot_id, len(db.catalogue()))
us = db.overview("USA")
india = db.overview("IND")
print(us["fred.USA.unemployment"].changes)
print(india["mospi.IND.cpi_headline_2024_linked"].context.latest_valid)

cpi = db.series("USA", "fred.USA.cpi_headline", transformation="yoy", frequency="M")
jobs = db.series("USA", "fred.USA.nonfarm_payrolls.yoy", snapshot_id=db.snapshot_id)
print(summarize(cpi, window=60, minimum=48, trend_periods=12).volatility)
print(rolling(cpi, window=60, minimum=48).rows[-1])
print(rolling_correlation(jobs, cpi, window=60, minimum=48, lag=1).rows[-1])
paths = base100(db.series("USA", "fred.USA.cpi_headline"),
                db.series("USA", "fred.USA.cpi_food"), start="2020-01-01")
print(paths.rows[-1])

cut = db.vintage("GDPC1", "2026-10-29", transformation="yoy")
print(cut.context.latest_valid.value, cut.definition.base_year)
print(db.compare("cpi_inflation", 2025).missing_countries)
tables = db.comparative_series("general_gov_gross_debt", 2023, 2025)
heat = db.heatmap(2025)["wdi.DEU.cpi_inflation"]
out = db.outlook("IND", "real_gdp_growth", start_year=2025, end_year=2027)
history = db.forecast_history("USA", "real_gdp_growth", 2027)
print(out.edition, [(r.period_end, r.record_class) for r in out.rows], history["reason"])
```

- `Research(snapshot_id=...)` verifies the active pointer, manifest, DuckDB digest, Parquet hashes and schemas. An explicit ID is an equality guard. An unknown ID fails closed. The reader loads this small snapshot once with fixed read-only queries, closes DuckDB and keeps that view until recreated. `verify_archive=True` also checks raw fingerprints and canonical SQL invariants.
- `catalogue(country=None)` lists exact queryable definitions. `series(country, series, ...)` validates the approved ISO3, exact ID and optional output frequency. Omit `transformation` for the supplied ID. `native` requires an original series. `yoy`, `mom`, `qoq`, `change_pp` and `monthly_mean` require a registered output. Invalid combinations raise `ValueError`. Dates use inclusive period starts in 1900–2200. Derived parents may precede the lower bound.
- Pages run oldest first. `limit` is 1–500, `offset` is 0–1,000,000, and `next_offset=None` indicates the last page. Context describes the full filtered range, including the latest valid row even on page one. Feature functions require a complete slice. Narrow the dates and include the required trailing history. Native decimal values remain decimal strings in CLI JSON.
- `overview(country, series=..., as_of=...)` takes up to 32 explicit IDs or returns WDI, historical WEO fiscal ratios and OECD CLI with additional US or India series. The India default uses the checked supplement if attached. Otherwise it exposes the distinct statement IDs. With a cutoff it also shows dated statements separately. No cross-provider filling.

## Information sets

An omitted cutoff means latest in the pinned data. A historical period filter alone still uses today's archived revisions. For a historical question, pass `as_of`. A date includes the whole information day. An offset-aware instant is normalized to UTC and excludes same-day date-only evidence and periods still open under the date rule. Naive times fail. [Strict availability](POINT_IN_TIME.md) is evaluated before selecting the last visible version per period. Unknown evidence is excluded. Every direct or intermediate parent of a saved transformation must survive selection.

A rolling path is **one information set**. Its earlier points can include revisions known by that cutoff. For real-time evaluation repeat the query with each origin’s own cutoff. Features never use a later reference period in a trailing window. No assumed release lags are applied.

- `alfred.USA.*` selects the latest verified canonical sample per period through the cutoff. A single advance print may lack a same-vintage denominator. `vintage(code, as_of)` separately reads exact sampled ALFRED dates for GDPC1, PAYEMS, INDPRO and RSAFS. A missing date fails. GDP and production bases come from that vintage’s metadata. Both legs of each ratio share that vintage.
- MoSPI’s longer headline CPI, IIP and GDP series carry the digest of the private supplement bound to this snapshot. The levels become visible at local receipt. Growth becomes visible at the later receipt of its parents. Only the official Combined CPI link crosses January 2025. Basket sensitivity remains. Component histories and legacy bases stay separate. `include_supplement=False` selects the canonical archive alone.
- `outlook` accepts annual WEO native target years, an optional exact edition and `as_of`. The default is the latest edition visible at that cutoff. India’s fiscal year labelled `2026` runs April 2026 through March 2027. Only `projection` means an explicit IMF forecast. Historical, staff and forward estimate classes stay distinct. `forecast_history` returns dated editions and percentage-point differences between confirmed forecasts for the same target. One archived edition gives an empty revision list with a reason.

## Numerical rules

| Result | Definition and limits |
|---|---|
| Changes | For positive eligible levels use `100 × (current / prior − 1)`. YoY lags are 12 months, 4 quarters or one annual label. MoM and QoQ use one period. A SAAR level ratio is simple growth. Rates, inflation and GDP shares use percentage-point differences. Signed balances, OECD CLI and life expectancy use native differences. |
| Previous and trend | Require exact calendar slots. A gap leaves the comparison empty. Direction compares two endpoints over the stated distance. No fitted slope. Changes and trend endpoints require matching release IDs. |
| Rolling statistics | Include the endpoint. Use numeric complete slots within the last `window` periods, minimum 2. Return valid count, mean, sample SD with divisor `n−1`, midrank percentile `100 × (below + tied / 2) / n` and z-score. A missing endpoint, insufficient observations or zero SD disables the affected statistic. |
| Volatility | Sample SD of valid adjacent one-period changes ending inside the trailing window. The earliest change can use one earlier level. The same minimum applies to pairs. No annualization. |
| Correlation | Trailing Pearson on exact pairs of rates, ratios or changes, minimum 3. `lag=k` pairs `x[t−k]` with `y[t]`, 0–120 periods. An absent final pair or constant input gives no coefficient. Correlation is descriptive. Overlapping YoY windows and trends can inflate association. |
| Base 100 | Up to ten positive level or suitable index paths, each divided by its own exact common base and multiplied by 100. Missing slots remain empty. Excludes rates, signed values and amplitude-adjusted CLI. This compares relative paths without linking series. |
| Heatmap | WDI country-indicator z-score over the last ten annual labels by default, including the target, minimum eight. No fallback for missing targets. A high value means unusually high relative to its own history. |

The maximum window is 366 slots. Default overview settings are window / minimum / trend distance. Annual uses 10 / 5 / 3, quarterly 20 / 8 / 4, monthly 60 / 24 / 12, weekly 52 / 26 / 4, fortnightly 26 / 13 / 2 and daily 90 / 45 / 30 calendar days. Nulls and partial periods cannot become valid endpoints. Monthly means inherit warehouse weekday completeness checks, including possible holiday gaps. Freshness uses the last valid period end against the cutoff or snapshot review day and the registered review threshold. It says nothing about an exact release schedule.

## Comparison boundaries

`compare` and `comparative_series` use a fixed annual label, up to ten distinct countries and at most 50 years per request. See [annual definitions](../reports/04_data_dictionary.json). Use `source="imf"` for annual WEO GDP growth or period-average inflation. Default GDP growth, CPI, ILO unemployment, constant 2015 USD per capita, current account, trade, population and life expectancy use WDI. Debt and general government net lending use historical WEO. No PPP conversion is available.

Panels separate provider, indicator, registered comparison key, units, scale, currency, price and index bases, adjustment, frequency, convention, exact dates, release and record class. `highest()` requires a single compatible panel with at least two usable readings and confirmed reporting months. WDI tables show year labels without ranking. WEO months marked absent remain unranked. Each table includes sample count and missing ISO3 codes. Pairwise features also reject divergent snapshot IDs, cutoffs, frequencies, fiscal conventions and unverified cross-country annual alignment. No annual-to-quarterly matching or interpolation.

## Purchasing power and transitions

The purchasing-power view uses one original monthly US CPI-U series (CPIAUCNS) or the Indian official linked All India Combined headline index, over exactly 12, 36 or 60 months to the selected reference month. Let B be that starting index and I the index for a given month. The chart shows 100 × B / I in starting-month local currency. A basket costing 100 initially would cost 100 × I / B at the end. These calculations hold cash fixed, exclude income and interest, and retain gaps. Neither value converts one currency to another.

The next-quarter panel filters the existing retrospective rules-based transition table by starting label. Bar lengths are counts divided by the number of observed transitions from that label. Each displayed count represents an observed pair of adjacent quarters. The final quarter has no known successor. These frequencies are descriptive, separate from mixture-model probabilities and forecasts.

## Perspectives

All four views use the current reviewed edition. Both interactive illustrations are calculations under user assumptions. No predictive model was fitted for them. Control limits bound the illustrations and do not estimate likely outcomes.

- **Household budget.** Starting monthly pay is 100. At month t, pay is 100 times (1 + annual pay change / 100) raised to the number of completed anniversaries. Costs start at the selected spending amount and move with the national headline CPI. The matching annual pay increase is the compound growth rate of that index between the two endpoint months. Missing CPI months do not count as shortfalls. A pay change of 4% and initial spending of 80 are editable examples.
- **Industry.** Compare the real GDP annual growth rate for a quarter with the year-over-year change in average industrial output. All three monthly levels must exist in each of the two matched quarters. Subtract GDP growth from industrial growth in percentage points. The difference does not measure industry's contribution to GDP. India uses fiscal quarter labels. No seasonal adjustment has been assumed for Indian production.
- **Output per person.** Compare WDI real GDP growth with growth between adjacent WDI labels for constant 2015 USD per person. Missing intermediate years prevent the growth calculation. These averages cannot establish distributional effects, wage gains or changes in inequality.
- **Public debt.** Use a published IMF debt and net lending pair for the same country, edition and year. Both are percentages of GDP. For nominal GDP growth g expressed as a fraction and budget balance b expressed in percentage points of GDP, the next ratio is D / (1 + g) − b. Stabilising net lending equals D / (1 + g) − D. Both paths apply fixed balances for five years with no stock-flow adjustments or feedback from the budget to growth. Default growth of 5% and a balance improvement of 1 percentage point are examples. A positive shift raises net lending and reduces borrowing.
