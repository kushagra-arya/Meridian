# Data coverage expansion and decision

**US GDP nowcasting meets the readiness screen for the specified verified-vintage evaluation. India headline CPI meets it for a latest-revised benchmark using MoSPI's official link. India GDP nowcasting and total IIP forecasting remain below their minimums.** These are data decisions. Performance still needs to be measured in the modelling phase.

## US GDP

The three-quarter pilot covered 2022 Q1, 2023 Q3 and 2026 Q3. All nine month-end origins passed. Following the pilot, the bounded collection tested 19 quarters from 2022 Q1 through 2026 Q3, with history back to 2003 for each requested vintage. The pilot and expansion used 36 ALFRED requests and retrieved about 1.68 MB. Private receipts and response bytes live under `data/coverage/us/`.

| Evaluation window | Attempted | Eligible | With total IP | With retail |
|---|---:|---:|---:|---:|
| End of month 1 | 19 | 17 | 17 | 17 |
| End of month 2 | 19 | 18 | 18 | 17 |
| End of month 3 | 19 | 19 | 19 | 17 |

Each accepted origin has at least 60 prior aligned quarters, four recent aligned quarters, a payroll YoY signal and a later observable first-estimate GDP YoY outcome. The GDP level and its year-earlier denominator come from the same BEA first-estimate date. ALFRED confirmed all 19 release dates and supplied both levels. The quarter's level was unavailable on the preceding information day. The 2025 Q3 target uses the December 23 initial estimate. Each month's count is a separate evaluation window on the same 19 quarters.

The first two month-end windows for 2025 Q4 and the first for 2026 Q1 failed the payroll or recent-quarter requirements. Retail has additional gaps, so the readiness decision applies to the GDP/payroll design. IP is available at every eligible cutoff. Historical training features and labels are constructed using the information available by the evaluation origin. They can include revisions already known by that date. The held-out score target is the first-estimate YoY. Treat the September 2023 shift from chained 2012 to chained 2017 dollars within each vintage. All ratios use two levels on the same reference basis. [ALFRED observations documentation](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) · [Origin evidence](07_us_vintage_origins.csv) · [Release date map](../config/vintage_extension.yaml)

## India

The official NSO client identified working national API routes for 2024-base CPI, 2022–23-base total IIP and quarterly GDP. The CPI route is `getCPIData`. The 2024 inputs returned empty data on the older `getCPIIndex` route. The public HTTPS endpoints served the bounded queries without a login. Collection reconciled 24 year-sized requests and independently matched five values in MoSPI releases. Private selected rows and verified response receipts live under `data/coverage/india/`. [NSO official client and schema](https://github.com/nso-india/esankhyiki-mcp)

| Target | Verified span | Levels | YoY changes | Decision |
|---|---|---:|---:|---|
| Combined headline CPI, 2024 base with official link | Jan 2013–Nov 2026 | 167 | 155 | Pseudo-real-time benchmark |
| Real GDP, constant 2022–23 prices | FY2022–23 Q1–FY2026–27 Q2 | 18 | 14 | GDP nowcast blocked |
| Total IIP, 2022–23 base | Apr 2023–Oct 2026 | 43 | 31 | Forecast blocked |

- **Headline CPI:** The official back series covers January 2013 through December 2024. January 2025 onward uses the current series. MoSPI linked the headline index using the 2025 overlap. With the official link and a hypothetical one-month reporting delay, the counts are **34, 32 and 29** at the one-, three- and six-month horizons, above the 24-holdout minimum. The linked historical segment alone produces 11, 9 and 6 origins. The current-basket segment alone produces zero. Report any benchmark across the link as sensitive to the basket change. Verified release-time origins remain zero. Keep the published weights and components on their own histories. [MoSPI linkage FAQ](https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf) · [November CPI statement](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf)
- **GDP and IIP:** GDP overlaps the lagged total IIP signal for 9, 10 and 10 quarters before testing historical availability. The policy requires 60 prior quarters plus 12 holdouts. Total IIP also falls short of its own 96-month plus 24-holdout policy. Probes for FY2020–21 and FY2021–22 GDP and 2022 IIP returned no rows at the requested bases. The CPI endpoint rejected a December 2012 request. No older bases were spliced in. [June/September fiscal-quarter evidence](https://www.mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf) · [October IIP statement](https://mospi.gov.in/uploads/latestReleases/latest_release_1796034034695_65895831-21ce-48a0-91b9-d870b045084a_IIP_Press_Release_October_2026.pdf) · [Earlier-period probes](07_india_earlier_checks.json)
- **Other decisions:** Indian CPI break analysis can conditionally screen the older segment descriptively while treating the basket change as documented. GDP breaks, regime detection, exact CPI decomposition and scenarios still lack the required histories or weights. The RBI, complete weights and earlier WEO edition gaps retain their prior scope. [Updated 190-decision matrix](07_data_coverage_decision.csv) · [India API evidence](07_india_evidence.json)

## Using the supplemental data

The checked supplemental data are private. They have read-only accessors and an updated readiness matrix. The canonical warehouse and daily refresh still operate on their existing approved inventory. The coverage decision links the frozen canonical snapshot to exact local supplemental input digests.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m meridian.pit.extension --pilot
& $py -m meridian.pit.extension
& $py -m meridian.pit.india_extension
& $py -m meridian.pit.coverage_review
```

The collectors reuse verified cached inputs on reruns. The US collector checks retained bytes against the receipts. The India collector validates the saved official rows and links them to the response digests. `coverage_review` checks the current warehouse and rewrites only the updated reports. It performs no network requests.

```python
from meridian.pit.extension import read_us_panel
from meridian.pit.india_extension import read_india

vintage = read_us_panel("GDPC1", "2022-01-31")
unit, values = vintage["metadata"]["units"], vintage["values"]
india_headline = read_india("cpi")
```

**Next phase scope.** Proceed with the prespecified US GDP/payroll real-time evaluation and the labelled India headline CPI benchmark when you choose to begin modelling. Hold India GDP and IIP models until an official compatible history meets the minimums. Treat exact contributions, RBI expansion and older WEO editions as separate data tasks. [Machine-readable decision](07_data_coverage_decision.json)
