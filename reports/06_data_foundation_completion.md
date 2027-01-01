# 06 · Data foundation completion

**Data gate: PASS_WITH_LIMITATIONS** · 2026-12-27T10:02:29.635245+00:00 UTC. User approval is pending.

Approve the foundation for descriptive comparisons and scoped US latest-revised research. Expand verified vintages and Indian histories before claiming real-time model readiness.

Verified snapshot `6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd` (schema 1, build 04.1). Canonical [Parquet folder](../data/warehouse/snapshots/6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd/) and [DuckDB catalogue](../data/warehouse/snapshots/6129e31c42140c709544e8bd31e9394ffff40251fe9765d8890241873cdf80fd/meridian.duckdb). The current pointer is data/warehouse/CURRENT.json. These links require local state.

**34,243 source records, 9,100 derived records, 174 native series and 0 quarantined rows.** The suite ran 81 tests and skipped 0. Duplicate keys totaled 0. Projection leaks totaled 0. 18 native series exceed the reference-age thresholds.

## Source health

| Source | Last result | Last check UTC | Stale | Checked rows on last attempt | Access |
|---|---|---|---:|---:|---|
| fred | unchanged | 2026-12-27 | 0 | 207 | automated |
| wdi | unchanged | 2026-12-27 | 13 | 240 | automated |
| alfred | unchanged | 2026-12-27 | 0 | 83 | automated |
| imf | unchanged | 2026-12-27 | 0 | 8 (edition check) | automated |
| oecd | unchanged | 2026-12-27 | 0 | 120 | automated |
| mospi | unchanged | 2026-12-27 | 3 | 3 | legacy_only |
| mospi-release | manual | — | 0 | — | manual |
| rbi | manual | 2026-12-27 | 2 | 6 | manual |

FRED and ALFRED require FRED_API_KEY. MoSPI's legacy API requires MOSPI_USERNAME and MOSPI_PASSWORD. A successful legacy check cannot refresh newer bases. The dated PDFs need reviewed replacements. RBI requires a reconciled official extract. See [manual import](../docs/INGESTION.md#manual-rbi-input).

## Historical coverage

Dates below cover non-null published or provisional periods. Rows include missing markers, repeated historical vintages and forecasts. The outlook column combines explicit projections and forward staff estimates. Other estimates stay separate. Bytes are actual selected local bundle file lengths, including repeated response copies. They exclude the separately counted Parquet and DuckDB files. Country and provider tables describe the same storage.

### Sources

| Group | Series | Rows | Published | Provisional | Estimates | Outlook | Missing | Vintage | Local only | First | Last | Bundle bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| alfred | 6 | 1426 | 1408 | 0 | 0 | 0 | 18 | 1426 | 0 | 2023-01-01 | 2026-11-30 | 1651473 |
| fred | 15 | 25853 | 24615 | 0 | 0 | 0 | 1238 | 0 | 25853 | 1999-12-30 | 2026-12-22 | 25102834 |
| imf | 40 | 1253 | 1007 | 0 | 36 | 210 | 0 | 0 | 0 | 2000-01-01 | 2026-03-31 | 1797813 |
| mospi | 3 | 329 | 329 | 0 | 0 | 0 | 0 | 0 | 329 | 2012-01-01 | 2026-03-31 | 458848 |
| mospi-release | 14 | 48 | 35 | 13 | 0 | 0 | 0 | 0 | 0 | 2024-04-01 | 2026-11-30 | 77308 |
| oecd | 10 | 3230 | 3230 | 0 | 0 | 0 | 0 | 0 | 3230 | 2000-01-01 | 2026-11-30 | 12343455 |
| rbi | 6 | 24 | 9 | 15 | 0 | 0 | 0 | 0 | 0 | 2025-09-01 | 2026-12-18 | 29902 |
| wdi | 80 | 2080 | 1547 | 0 | 520 | 0 | 13 | 0 | 2080 | 2000-01-01 | 2025-12-31 | 6616611 |

### Countries

| Group | Series | Rows | Published | Provisional | Estimates | Outlook | Missing | Vintage | Local only | First | Last | Bundle bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| BRA | 13 | 658 | 581 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2083372 |
| CAN | 13 | 659 | 582 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2084250 |
| CHN | 13 | 659 | 582 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2083729 |
| DEU | 13 | 659 | 582 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2083062 |
| FRA | 13 | 659 | 582 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2082513 |
| GBR | 13 | 659 | 582 | 0 | 55 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2083673 |
| IND | 36 | 1060 | 953 | 28 | 57 | 21 | 1 | 0 | 860 | 2000-01-01 | 2026-12-18 | 2600643 |
| JPN | 13 | 659 | 579 | 0 | 57 | 21 | 2 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2083347 |
| KOR | 13 | 635 | 556 | 0 | 57 | 21 | 1 | 0 | 531 | 2000-01-01 | 2026-11-30 | 2057652 |
| USA | 34 | 27936 | 26601 | 0 | 55 | 21 | 1259 | 1426 | 26384 | 1999-12-30 | 2026-12-22 | 28836003 |

Parquet occupies 3,265,456 bytes and DuckDB uses 274,432 bytes. The archive has 10 confirmed information dates. Verified first prints total 4. ALFRED and FRED overlap. The first weekly credit period begins in December 1999. WDI has 25 common annual labels.

## Method decisions

V = READY_VERIFIED for the stated descriptive use only. P = READY_PSEUDO_REALTIME. C = CONDITIONAL. B = BLOCKED. See [all horizon decisions](06_module_readiness.csv) and the [minimum policy](../docs/POINT_IN_TIME.md).

| Method | IND | USA | CHN | JPN | DEU | GBR | FRA | CAN | BRA | KOR |
|---|---|---|---|---|---|---|---|---|---|---|
| break_cpi | B | P | B | B | B | B | B | B | B | B |
| break_gdp | B | P | B | B | B | B | B | B | B | B |
| cpi_contributions | B | B | B | B | B | B | B | B | B | B |
| cpi_forecast | B | P | B | B | B | B | B | B | B | B |
| gdp_nowcast | B | P | B | B | B | B | B | B | B | B |
| industrial_production | B | P | B | B | B | B | B | B | B | B |
| international_comparison | V | V | V | V | V | V | V | V | V | V |
| official_weo_outlook | V | V | V | V | V | V | V | V | V | V |
| regimes | B | P | B | B | B | B | B | B | B | B |
| scenarios | B | C | B | B | B | B | B | B | B | B |
| unemployment | B | P | B | B | B | B | B | B | B | B |

**Limits.** US latest-revised simulations retain revision bias. The ALFRED evidence is sparse. India has short same-base GDP, headline CPI and IIP samples, incomplete weights and manual RBI data. Do not splice bases. WDI labels may refer to different national reporting periods. A single WEO edition cannot establish historical accuracy.

## Operational verification

9 recorded local runs. Last-good snapshot reconciled against immutable manifests and reopened. Unresolved critical issues: none.

The initial multi-source check rejected an interior GDP start date. The aligned retry succeeded. Two identical GDPC1 checks each returned three observations and retained the same snapshot. A [local transfer test](06_local_restore_check.json) restored the verified snapshot in an isolated workspace. The [run evidence](data_readiness.json) retains failures and recovery. Synthetic tests cover changed observations, new periods, revised editions, credentials, schema rejection, partial results, lock contention and interrupted publication. These fixtures are separate from provider outcomes.

The native CLI has been exercised locally. Windows Task Scheduler was not configured by this project. GitHub Actions is prepared, gated and unpublished. Only local state is configured. No hosted persistence, automatic transfers or schedule have been activated.

## Reproduction

Use a restored private archive or the approved backfill campaign. Commands are run from the repository root.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m meridian backfill --plan
& $py -m meridian backfill --pilot --resume
& $py -m meridian backfill --resume
& $py -m meridian warehouse build
& $py -m meridian warehouse verify
& $py -m meridian warehouse query global
& $py -m meridian warehouse query india
& $py -m meridian warehouse query us
& $py -m meridian refresh --dry-run
& $py -m meridian refresh
& $py -m meridian refresh --gate
```

[Daily operations and state transfer](../docs/REFRESH.md) · [Freshness](06_freshness.csv) · [Backfill](03_backfill_summary.md) · [Quality](04_data_quality.md) · [Point-in-time evidence](05_model_readiness.md)
