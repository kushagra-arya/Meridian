# 01 · MERIDIAN source feasibility

**Decision — review the shortlist before collection.** The strongest starting point is a ten-country WDI panel with WEO in a separate edition-aware table. Current Indian release tables are usable for reconciliation. US point-in-time access worked at one cutoff for all 15 candidates. Indian linked histories remain open. No modelling task is ready.

The [draft catalogue](../config/series_catalog.yaml) and [CSV](source_feasibility.csv) contain **192 mappings**. Of these, **188** have sampled values (185 time-series mappings and three static expenditure shares), **3** have metadata only and **1** needs manual access. These counts include parallel routes, alternatives and legacy bases.

## What was collected

Phase 01 sampled real observations across the sources. The 188 verified mappings include alternative views and three static weights. No production history has been archived. The playbook reserves connector development for Prompt 02, historical collection for Prompt 03 after catalogue approval, and incremental refresh for Prompt 06. Target about 2000 onward for global and US observations and about 2012 onward for compatible Indian data, respecting official series breaks. The size estimate below excludes a full vintage archive.

**MoSPI follow-up, 2026-12-27 UTC.** [Separate sanitized results](mospi_access.json) show authenticated requests for January 2024. CPI 2012 Combined returned 10 rows on each of two pages out of 28 reported total. IIP 2011-12 sectoral returned 10 on each of two pages out of 26. The pages were disjoint within each dataset. They test pagination for one month. No inference about newer bases or the NAS data route. The first page overlaps earlier public checks. Recheck the second page with `python -m meridian audit --source mospi-auth`.

## Evidence and replication

The [main reviewed JSON](audit_evidence.json) holds 128 local request receipts excluding the MoSPI follow-up from 2026-12-26 and 2026-12-27 UTC, including negative results. Each id resolves to the exact GET URL and parameters, request start, elapsed milliseconds, HTTP status, bytes read, type and digest. Two structural queries were stopped after 1,800,001 bytes. Their full size is unknown. The ledger includes the US key check and the 60-request US follow-up. Public documentation reads and the duplicate public replay are separate. The [series catalogue](../config/series_catalog.yaml) records provider contracts and permitted uses.

Commands from the root on CPython 3.12.10, Windows PowerShell.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m meridian validate
.\.venv\Scripts\python.exe -m meridian audit
.\.venv\Scripts\python.exe -m meridian audit --source history
.\.venv\Scripts\python.exe -m meridian audit --source releases
.\.venv\Scripts\python.exe -m meridian audit --source fred
.\.venv\Scripts\python.exe -m meridian audit --source us
```

Default replay checks the APIs and an RBI page. History checks two endpoint windows and one legacy CPI page. Releases checks the four small issue PDFs. Automatic page or file checks do not re-certify handwritten table readings. Recheck the named columns against each release when hashes change. Use [the US series guide](../docs/US_SERIES.md) for the separate US smoke check.

| Route / receipt | Observed result | Interpretation |
|---|---|---|
| FRED v1 | 200 for 15 metadata and 15 sample calls with 30 numeric observations in the US follow-up | [15 public definitions](../docs/US_SERIES.md) checked for native units, seasonality, owner, usage and timing |
| ALFRED | 200 for 15 vintage and 15 as-of calls with 30 vintage dates and 30 numeric observations | June 30, 2024 cutoff. First vintage and revision density still unproven |
| WDI wdi | 200 · 33,950 B · 160/160 non-null · 2023–25 | 80 pairs with two recent values each. Example BRA NY.GDP.MKTP.KD.ZG 2025 ≈ 2.286%. Dataset updated Dec 16, no cell publication clock |
| WDI wdi_early | 200 · 35,700 B · 99/160 non-null · 1960–61 | 61 nulls. Eight individual metadata responses succeeded after the combined metadata error |
| IMF weo_window | 200 · 11,365 B · 320 numeric cells · 2024–31 | 40 annual series. Mixed actuals, estimates and projections. Eight periods per key |
| IMF weo_first | 200 · 6,563 B · 40 cells · 1980–2012 | Earliest returned point per key, no continuity assertion. See country matrix |
| IMF fallback | DataMapper and local WEO page/archive 403. SDMX metadata 200 | Official October edition and historical forecast workbook listed on the web. Files not downloaded |
| MoSPI cpi_groups / cpi_item / cpi_back | 200 · 2,103 / 255 / 508 B · 10/28 and 1/1 in Jan 2024, 2/2 in Jan 2013 | 2012 basket. Combined CFPI, subgroups, rice PDS item and Back general found. Current group 8 gave 200 with zero rows |
| MoSPI mospi_iip | 200 · 2,043 B · 10/26, Jan 2024 | Sectoral monthly 2011-12 base, mining and manufacturing subsectors. No new-base inference |
| MoSPI NAS | Specification 200. No public data call to a private host | Quarter dimension confirmed. Separate dated GDP PDF contained real quarterly levels |
| OECD oecd_dsd / oecd_cli | 200 · 20,500 / 6,628 B · 22 numeric CLI rows, Jan 2025 | 10 requested economies present. Other economies and aggregates excluded. Single period, no vintage test |
| RBI rbi / rbi_file / rbi_rates_file | 200 HTML shell and 200 HTML in place of both spreadsheets | Public issue tables reviewed manually below. No stable DBIE API demonstrated |
| BLS bls_weights | Local 403 · 1,325 B | Public Table 1 in web documentation supports two weight candidates, no locally sampled series |
| Federal Reserve Board fed_h10 | 200 · 86,470 B · 5 daily INR/USD cells, Dec 14–18, 2026 | US release Dec 21. Independent fallback for bilateral exchange rate, separate from NEER |

Counts are non-null numeric observations within the indicated samples or selected manual table columns. Overlapping discovery requests are not additive. The IMF structure, codebook and metadata probes are separately indexed. A 200 with no SDMX series, HTML instead of XLSX, or a populated metadata dictionary never establishes observation coverage.

**Replay check, 27 December UTC.** The eleven default public calls and three early-history calls returned 200. The four release fingerprints and the RBI rates page matched the reviewed copies. The IMF structure digest changed, while the returned version, three dimension names and order stayed the same. All automated observation period sets matched. The original FRED-only command skipped without a key. After configuration, five GDPC1 checks passed, including the release lookup. The [15-series review](../docs/US_SERIES.md#authenticated-checks-on-2026-12-27-utc) also passed. GDP samples were Q2 and Q3 2026 in the current view and Q4 2023 and Q1 2024 in the historical view.

## Coverage by country

Each WDI cell is **early / latest**. Early is the first numeric year in the 1960–61 slice only. **M** means both early cells were missing. **V** means a verified 2025 latest value, **P** a verified but older 2024 latest. No early test establishes continuity to the latest year. Income is constant GDP per person. CA is current account share and life is life expectancy. [Warehouse definitions](04_data_dictionary.json) and full period lists in the JSON resolve each cell.

| ISO | Growth | Income | CPI | Unemployment | Population | Trade | CA | Life |
|---|---|---|---|---|---|---|---|---|
| IND | 61/V | 60/V | 60/V | M/V | 60/V | 60/V | M/V | 60/P |
| USA | 61/V | 60/V | 60/P | M/V | 60/V | M/P | M/V | 60/P |
| CHN | 61/V | 60/V | M/V | M/V | 60/V | 60/V | M/V | 60/P |
| JPN | 61/V | 60/V | 60/V | M/V | 60/V | M/P | M/V | 60/P |
| DEU | 61/V | 60/V | 60/V | M/V | 60/V | M/V | M/V | 60/P |
| GBR | 61/V | 60/V | 60/V | M/V | 60/V | M/V | M/V | 60/P |
| FRA | 61/V | 60/V | 60/V | M/V | 60/V | 60/V | M/V | 60/P |
| CAN | 61/V | 60/V | 60/V | M/V | 60/V | 61/V | 60/V | 60/P |
| BRA | 61/V | 60/V | M/V | M/V | 60/V | 60/V | M/V | 60/P |
| KOR | 61/V | 60/V | 60/V | M/V | 60/V | 60/V | M/V | 60/P |

**WEO first returned year / classification.** Each key also has eight annual values through 2031. V means an actual-data cutoff was returned for this key. P means numeric access is verified but the cutoff is missing. CLI V covers January 2025 only.

| ISO | Real growth | Avg CPI | Gross debt | Net lending | OECD CLI |
|---|---|---|---|---|---|
| IND | 1980/V | 1980/P | 1991/P | 1988/P | V |
| USA | 1980/V | 1980/P | 2001/P | 2001/P | V |
| CHN | 1980/P | 1981/P | 1995/P | 1982/P | V |
| JPN | 1980/P | 1980/P | 1980/P | 1980/P | V |
| DEU | 1980/P | 1980/P | 1991/P | 1991/P | V |
| GBR | 1980/P | 1980/P | 1980/P | 1980/P | V |
| FRA | 1980/P | 1980/P | 1980/P | 1980/P | V |
| CAN | 1980/P | 1980/P | 1980/P | 1980/P | V |
| BRA | 1980/P | 1980/P | 2000/P | 2001/P | V |
| KOR | 1980/P | 1980/P | 2012/P | 2012/P | V |

WEO publication was 2026-10-13 02:00 UTC. Country updates were Sep 24–30. Single-series attributes place India's last actual real growth in FY2025/26 (Apr–Mar, base FY2022/23) and US real growth in 2025 (Jan–Dec, chained 2017). The [WEO FAQ](https://data.imf.org/en/Datasets/WEO/Frequently-Asked-Questions) distinguishes country estimates from report forecast shading. Hold the other 38 series out of any actual-only comparison until resolved. WDI 2024 is a sampled common label across all eight measures. Fiscal/calendar and national revisions still need alignment.

The India GDP methodology in `imf_india` maps WEO label t to April t through March t+1. Its latest quarterly input ended in June 2026. The later MoSPI September quarter release below would introduce future information into an October WEO reconstruction.

## India release checks

| Receipt and official issue | Selected observations | Publication lag example |
|---|---|---|
| india_gdp · [Q2 FY2026-27](https://www.mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf) PDF p11 statements 1–2 | 30 levels across GDP, GVA, PFCE, exports and imports. Only Q1/Q2 of FY2024-25 to FY2026-27. Jun 2024–Sep 2026, INR crore, constant 2022-23 | Nov 30, 2026, 61 days after Sep 30 |
| india_cpi · [January](https://www.mospi.gov.in/uploads/latestReleases/latest_release_1770891893893_6b458c0a-c327-4fef-a554-41131ea67273_Press_Relase_of_CPI_for_Jan26.pdf) pp10,12,21 and india_nov · [November](https://mospi.gov.in/uploads/latestreleasesfiles/1797245162241-Press%20Release%20of%20CPI%20for%20November%202026.pdf) p6 | 4 combined index cells per issue, headline and divisions 01, 04, 07, both provisional. Three separate basket shares from FAQ 39 | Feb 12 and Dec 14, 2026, lags 12 and 14 days |
| india_iip · [October](https://mospi.gov.in/uploads/latestReleases/latest_release_1796034034695_65895831-21ce-48a0-91b9-d870b045084a_IIP_Press_Release_October_2026.pdf) p4 statement I | 10 levels across Oct 2025 and Oct 2026, general plus mining, manufacturing, electricity and gas, water/sewerage/waste | Nov 30, 2026, 30 days |

The GDP release directs readers to [NAS 2026 statements 8.18.1 and 8.18.2](https://www.mospi.gov.in/publications-reports/innerpage/2861). The [FAQ](https://mospi.gov.in/faq) anticipated a GDP back series by December 2026. No downloaded historical file verifies its delivery or consistent revisions. Keep all older bases separate. Quarter-end values on these statements cannot establish publication history.

CPI 2024 uses a new classification and HCES 2023–24 weights. The combined shares for food and beverages, housing/utilities and transport are 36.753%, 17.665% and 8.796%. Preserve source precision. The release describes a **general-only** back series for Jan 2013–Dec 2024, 2025 overlap and combined linking factor 0.5267. No linked file was ingested. Never extend the link to divisions or mechanically splice the 2010, 2012 and 2024 baskets. Legacy rice and CFPI are separate definitions. Employment and retail have no audited consistent high-frequency panel here. PFCE is quarterly consumption, never a synthetic monthly retail series.

### RBI manual tables

| Source and receipt | Sample | Reference end to issue |
|---|---|---|
| [WSS 5](https://rbi.org.in/scripts/WSSView.aspx?Id=28927) rbi_rates | Six week-end policy repo snapshots, Dec 19, 2025–Dec 18, 2026 | 7 days to Dec 25, no inference on decision time |
| [WSS 4](https://www.rbi.org.in/Scripts/WSSView.aspx?Id=28701) rbi_credit and [WSS 6](https://www.rbi.org.in/Scripts/WSSView.aspx?Id=28703) rbi_money | One SCB credit YoY cell Aug 31, two M3 levels Mar 31 and Aug 31, 2026 | 11 days to Sep 11 for Aug 31 |
| [Bulletin 32](https://www.rbi.org.in/Scripts/BS_ViewBulletin.aspx?Id=24626) rbi_trade | 12 monthly cells for DGCI&S exports and imports, USD million, Sep 2025 and May–Sep 2026 | 56 days to Nov 25 from Sep 30 |
| [Bulletin 37](https://www.rbi.org.in/Scripts/BS_ViewBulletin.aspx?Id=24631) rbi_fx | Three INR NEER readings, 40 currencies trade-weighted, base 2015-16. Oct 2025, Sep and Oct 2026 | 25 days to Nov 25 from Oct 31 |

Lags describe the inspected publication and latest reference cell, not necessarily the earliest public availability. Preserve provisional flags and distinguish policy changes from repeated snapshots. See the [refresh guide](../docs/REFRESH.md) for manual source updates.

## Size projection after approval

The 192 routes include 15 duplicate vintage channels, static weights and alternative definitions. A planning envelope is roughly 160–175 active time series before vintage expansion. At 120 annual mappings × 20–60 years, allow 2,400–7,200 rows. Another 30–40 monthly or quarterly series × 10–30 years × 4–12 periods adds 1,200–14,400. Allow roughly 1,000–6,000 weekly/fortnightly rows and 7,500–30,000 daily rows (3–4 series, 250 trading days, 10–30 years). Total **about 12,000–58,000 rows** for single snapshots. At 0.5–1 kB per row, budget 6–58 MB plus indexes and authorized originals. Twenty complete copies would cost approximately 120 MB–1.16 GB before compression. Actual ALFRED revision density and archive storage remain unknown.

## Decision by use

Ready means usable for that narrowly defined task now. Conditional means access is demonstrated but named data checks remain. Blocked means a required input or validation route is absent. No fit, backtest or forecast was attempted.

| Use | Verdict | Requirement before use |
|---|---|---|
| US GDP nowcast | conditional | GDPC1 and predictors sampled at one cutoff. Recover first prints and test multiple release cutoffs, lagged vintages and contiguous quarters |
| India GDP nowcast | blocked | Validate current-base continuous quarters and release revisions. Only six nonconsecutive quarters per level reviewed. Confirm timely IIP and financial history |
| US CPI forecast | conditional | Current and as-of CPIAUCNS sampled. Validate continuous history and release timestamps, distinguish CPIAUCSL revision history, check annual change eligibility and evaluation windows |
| India CPI forecast | conditional | Verify official general back file, coverage through rebasing, first releases, 12-month pairs and enough held-out months |
| US decomposition | blocked | Two public relative importance entries only. Need synchronized NSA component histories, complete hierarchy and period weights |
| India decomposition | conditional | Same-base levels and three shares seen. Require all 12 divisions, precise weights, compatible prior-year points, revision rules and headline reconciliation |
| International comparison | conditional | 2024 WDI presence check ready. Align reference years and source definitions, classify 38 WEO cutoffs and check fiscal perimeter and historical gaps |
| Structural breaks, both countries | blocked | Need long consistent samples, documented methodology breaks, gap masks and real-time revision controls |
| Regimes, both countries | blocked | Need synchronized histories spanning several cycles with as-of predictors and validation dates |
| Scenarios, both countries | blocked | Need approved shock definitions, consistent baselines, exposure relationships and scenario validation. No such design or data approved |

**Proposed order.** Start with WDI plus separately classified WEO. For the US prioritize GDPC1, CPIAUCNS, CPIAUCSL, INDPRO, PAYEMS, UNRATE, RSAFS, FEDFUNDS, DGS2 and DGS10 with their ALFRED equivalents. For India prioritize current-base GDP/GVA and expenditure, headline CPI and compatible shares, IIP and four sectors, then RBI repo, credit, M3, NEER and trade. Keep OECD, Board H.10, US oil, credit, trade and CPI detail optional. Legacy preview rows are diagnostic only. Await explicit approval before collection.
