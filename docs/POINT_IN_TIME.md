# Point-in-time access and readiness policy

## Local usage

Use the verified Phase 04 warehouse and the native environment from the repository root. All commands run offline. The query commands are read-only. The audit writes summaries, registers the snapshot and appends previously unseen changes locally.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m meridian.pit audit
& $py -m meridian.pit verify
& $py -m meridian.pit latest --series fred.USA.real_gdp --limit 2
& $py -m meridian.pit as-of --series alfred.USA.real_gdp --cutoff 2026-10-29 --limit 1
& $py -m meridian.pit as-of --series alfred.USA.real_gdp --cutoff 2026-12-26 --limit 1
& $py -m meridian.pit initial-release --series alfred.USA.real_gdp
& $py -m meridian.pit revisions --series alfred.USA.real_gdp --limit 2
& $py -m meridian.pit coverage --series alfred.USA.real_gdp
& $py -m meridian.pit as-of --lane projections --series imf.IND.real_gdp_growth --cutoff 2026-10-13T02:00:00Z
& $py -m meridian.pit pseudo --series fred.USA.real_gdp --cutoff 2020-09-30 --limit 1
& $py -m unittest discover -s tests -v
```

For the later quantitative engine, load once per process or analysis batch. Reopen after new validated inputs. The warehouse helper checks Parquet hashes, manifest links, source fingerprints and SQL invariants, then uses a locked read-only connection. Values remain decimals. Use stable native IDs, never an indicator name alone.

```python
from meridian.pit import open_history
from meridian.pit.readiness import exact_yoy

history = open_history()
sid = "alfred.USA.real_gdp"
latest = history.latest(sid)
known = history.as_of("2026-08-31", sid)
published_growth = exact_yoy(known)
initial_levels = history.initial_release(sid, cutoff="2026-08-31")
changes = history.revisions(sid, cutoff="2026-08-31")
coverage = history.coverage_by_vintage(sid)
outlooks = history.as_of("2026-10-13", "imf.IND.real_gdp_growth", lane="projections")
proxy = history.pseudo_real_time("2020-09-30", "fred.USA.real_gdp")
```

The normal return is one latest eligible value per series, period and compatible definition. The optional missing=True retains missing rows. The CLI limits displayed results, not the underlying selection. The raw archive remains the authority. Identity includes provider channel and definition. Do not add FRED and ALFRED together or silently fall back from an unavailable ALFRED value to FRED. A sparse new snapshot does not erase unrelated periods.

## What a cutoff proves

- **Bare dates** are inclusive information-day queries. Timestamped releases are compared to the end of that UTC date. Date-only evidence stays a date. For an explicit instant, a UTC offset is mandatory. Convert it to UTC and admit date-only evidence only through the preceding UTC day. A period ending on that UTC day also waits until the day closes. This conservative convention never fabricates an intraday release time. It is not a trading-time calendar.
- **Verified vintage** requires the [ALFRED real-time interval](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) to match the requested snapshot and a valid latest provider vintage no later than the cutoff. Use the actual snapshot day, never move a captured value backward to an earlier publication based only on a series-wide date. Between captures, results are the last evidenced values. Intermediate revisions may be missing.
- **First release** requires a period-specific match to the reviewed [BEA advance calendar](https://www.bea.gov/news/schedule/full) or [BLS release calendar](https://www.bls.gov/schedule/2026/), verified ALFRED snapshot and matching vintage date. An earliest sample alone is insufficient. Three advance GDP levels and one headline CPI level qualify. A level is not a first-release growth rate. Both levels must exist at the same cutoff for YoY.
- **Dated issues** use the archived document or edition and its publication date or timestamp. IMF actuals use the archived provider cutoff. The October 2026 edition is excluded before its recorded publication. Use the projections lane for external projections and forward estimates and the estimates lane for remaining IMF staff estimates and WDI estimates. Only the observed lane is used for economic targets. It includes explicitly provisional observations with their flags.
- **Local observations** start at first verified local retrieval. Most of this history became observable to this pipeline only on 27 December 2026 UTC. A few earlier same-day ingestion receipts predate the backfill. Neither old reference periods, updated-at strings nor assumed lags create verified publication history. Unknown availability is excluded by strict queries. No forecast can enter the observed lane even when its reference period passes.
- **Pseudo-real-time** is opt-in for latest-revised FRED monthly and quarterly series. Require one complete following calendar month after period end. At a September 2020 close this permits GDP through June 2020. The delay is an explicit benchmark convention, not an estimate of the actual publication timestamp. It does not remove revision bias. No India proxy timing rule was approved.

## Local revision history

`python -m meridian.pit sync` scans verified archived snapshots and validated local intake bundles of matching native metadata, then appends changes under the ignored `data/point_in_time/changes/` directory. Run it after new validated intake and before retiring an old snapshot. The audit also runs sync. No background scheduler is installed. The first observation remains in its original immutable bundle. Registrations under `snapshots/` point to the original manifests. Retain those source bundles, manifests and snapshots.

Changes compare value and status within an economic definition and period, ordered by evidence date. Equal duplicate pulls do not create revisions. A later missing value suppresses a prior value at that cutoff. Definition changes stay separate. Each local event has a deterministic ID, raw hashes, original run and observation IDs, old/new evidence, observed retrieval timestamp, known-by precision and publication evidence if present. A difference between sampled ALFRED dates shows a revision occurred by the later capture. It does not prove when inside the interval. WEO changes are edition updates, not target revisions. No whole-database copies are generated per cutoff.

The [verified manifest](../reports/05_verified_manifest.json) pins the active snapshot and its files, policy, code, intake manifests, journal and report checksums. Verify again after a rebuild. New editions and calendar updates require review of the frozen review_date and official release evidence before executing a new audit. No future calendar is inferred from cadence. Unknown next dates remain blank in [the series audit](../reports/05_series_eda.csv).

## Decision rules

These are conservative project screening thresholds, not claims of statistical sufficiency. They are specified in [the versioned policy](../config/point_in_time.yaml). The first three counts below mean prior usable points, minimum scored holdout and required contiguous recent inputs. A pseudo decision also requires at least one contiguous usable span as long as the initial training minimum. Counts do not imply fitted models. One horizon can reuse the same target periods as another.

| Method | Minimums | Reason and later baseline |
|---|---|---|
| GDP nowcast | 60 quarters, 12 holdouts, 4 recent | Fifteen years allow more than one macro environment. Three held-out years cover seasonal rotations. Compare to prior-quarter growth persistence and an expanding mean. |
| CPI YoY | 120 months, 24 holdouts, 12 recent | Ten years provide ten seasonal cycles. Hold back two years. Compare with persistence and the same month a year earlier. |
| IP YoY and unemployment level | 96 months, 24 holdouts, 12 recent | Eight years support a small seasonal benchmark with a two-year evaluation. Use seasonal naive IP and unchanged unemployment. |
| Regimes | 80 quarters, 16 holdouts, 4 recent | Rare transitions require longer growth and inflation overlap. Later compare with unchanged classification. Calendar length alone cannot certify actual regime transitions. |
| GDP breaks | 48 prior quarters, 8 later endpoints, 12 recent | Allow prospective monitoring after a 12-year baseline and minimum three-year recent support. No-change is the reference. |
| CPI breaks | 96 prior months, 12 later endpoints, 24 recent | Allow multiple seasonal cycles on the historical side and two recent cycles. Inspect documented measurement changes first. |
| CPI contributions | 13 consecutive compatible months and complete weights | Prior-year index pairs require a year of history. Require the entire mutually exclusive hierarchy, geography, validity and published contribution method. No performance holdout for deterministic accounting. |
| Scenarios | 80 aligned quarters, 16 diagnostic dates, 4 recent | Two lagged exposures plus a few own lags require a low-dimensional design. Shock magnitudes, rank, stability and collinearity still need review. No-shock is the reference. No causal claims. |
| WDI comparison | One complete common provider label across eight indicators and ten countries | Descriptive label comparison only. Check reporting calendars, concepts and denominators before any stronger claim. |
| WEO display | One documented edition with an explicit projection label | Supports displaying that edition only. Historical accuracy requires more editions and matched target vintages. |

**Expanding windows.** Use a fixed policy first, then expand using only information eligible at each origin. No random splits. Score 1, 3 and 6 months from the origin month, with the last monthly signal at most origin minus one month in the pseudo path. Require a prior-year comparator for the scored month and twelve recent monthly points. Missing periods break runs. The historical count may span disjoint earlier runs, while all lags use exact calendar offsets. The first warm-up year is excluded from the YoY grid. Missing transformed slots include invalid denominators or unavailable required signals. Continuous segments, date bounds and horizon counts are in the matrix. The origin file stores dates only.

**GDP information sets.** M1/M2/M3 are successive month closes of the same target quarter. Use the prior four quarterly target changes and the payroll YoY signal from the preceding month available under the chosen convention. At M1 this is the last month of the prior quarter. At M2 and M3 the current quarter supplies one and two observed months respectively. Require prior eligible aligned quarters. Add IP, unemployment or retail only when their matching vintages pass. A missing primary signal requires separately evaluating a target-only baseline. For India use the national total production series, never the mining subset. The December 26 capture is a partial December information set. No fourth-quarter outcome is available.

**Other dependencies.** Use headline NSA CPI separately from seasonally adjusted changes. Sparse Indian releases do not establish adjustment or long-run comparability. Use quarterly growth with quarter-end inflation only after both have been released. Retrospective diagnostic endpoints occur at the following month close and do not predict a future regime or break. Check rebasing and metadata changes before statistical interpretation. Scenarios use prior-quarter-close payroll growth and effective funds rates for the US, or total IIP and credit growth for India only if aligned. The descriptive [correlations](../reports/05_correlations.csv) show why adding correlated activity predictors could be unstable. Review lag structure and small-sample risk before authorizing any scenario design.

**Statuses.** READY_VERIFIED is evidence for the exact stated task, here only label comparisons and official outlook display. READY_PSEUDO_REALTIME permits proposing a latest-revised exercise with disclosed assumptions. CONDITIONAL means a named design dependency remains. BLOCKED means missing or inadequate inputs. Zero verified forecasting origins is a substantive result. No table entry is approval to fit models.
