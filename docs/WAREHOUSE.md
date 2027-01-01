# MERIDIAN · Local warehouse

The [quality report](../reports/04_data_quality.md) describes the actual snapshot. The [dictionary](../reports/04_data_dictionary.json) contains versioned series metadata, DuckDB column types and view definitions. Provider terms still apply. Neither local observations nor example result rows are committed.

## Windows reproduction

From the repository root with CPython 3.12.10 and the complete Phase 03 directory:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
$py = ".\.venv\Scripts\python.exe"
& $py -m meridian warehouse build
& $py -m meridian warehouse build
& $py -m meridian warehouse verify
& $py -m unittest discover -s tests -v
```

The second build regenerates all Parquet files in staging and requires identical SHA-256 digests, schema, row counts and view results for the same snapshot identity. The [repeat check](../reports/04_rebuild.json) records the comparison. The test suite runs a separate pair of builds in a temporary directory when the archive is present. It corrupts a temporary copy to test rejection. A machine missing the private archive skips that integration test. There is no network fallback.

The following optional command requests a single World Bank observation for 2024, compares it to the frozen archive and records the result. A later source revision can legitimately differ. It never changes the warehouse.

```powershell
& $py -m meridian warehouse spot-check
```

### Read queries

```powershell
& $py -m meridian warehouse query global
& $py -m meridian warehouse query us
& $py -m meridian warehouse query india
& $py -m meridian warehouse query metadata
& $py -m meridian warehouse query cpi
& $py -m meridian warehouse query outlook
& $py -m meridian warehouse query changes
& $py -m meridian warehouse query counts
```

These are named, fixed queries. [SQL, row counts and result digests](../reports/04_query_checks.json) are reproducible without storing the full result sets in the shared reports. Use this Python example from the project root for custom read-only queries.

```python
from meridian.warehouse.build import verify
from meridian.warehouse.catalog import connect

folder, manifest = verify()
with connect(folder) as db:
    print(db.execute("""
        SELECT o.period_label_native, o.value, r.canonical_unit, r.seasonal_adjustment
        FROM latest_observations o JOIN series_registry r USING(series_id, metadata_version)
        WHERE o.series_id = ? ORDER BY o.period_start DESC LIMIT 4
    """, ["fred.USA.real_gdp"]).fetchall())
```

## Snapshot and publication contract

- `data/warehouse/CURRENT.json` points to `snapshots/<snapshot_id>/`. The ID incorporates the campaign files, contracts, source mappings, configuration, Python package source, schema/build versions, PyArrow and DuckDB versions. The time of execution and absolute project path do not define the ID.
- Parquet is canonical. Eleven typed Zstandard-compressed files suffice at this scale. No country or date partition trees are necessary. The DuckDB file contains views and a snapshot-day macro. It stores no competing copy of the observations. SQL reads use a read-only connection restricted to the selected files, with external access disabled and configuration locked.
- A single writer validates the job index against source events and checkpoints, inspects all run bundles and independently reconciles retained observation payloads. Staging must pass Arrow and SQL validation, manual reference comparisons and a second input fingerprint. The writer publishes to a fresh directory, verifies the local DuckDB paths after closing and reopening, then atomically replaces CURRENT.json. A failed build leaves the previous published pointer intact. Old snapshots remain separately addressable. Do not edit published Parquet.
- The DuckDB views bind absolute local paths. For portability copy the Parquet snapshot and its manifest, omitting the machine-specific DuckDB file. With the same archive at the destination, rerun build to reconstruct the catalogue. Parquet readers can also read the files directly.

## Keys and meaning

| Relation | Unique key and use |
|---|---|
| series_registry | series_id plus metadata_version. Retains source id, dataset, unit, scale, currency, adjustment, base, calendar, attribution, mapping, method and parent. definition_id identifies economically compatible inputs within a series. Four CPI series have different release metadata for the same definition. current_series is one row per stable ID. |
| observations | observation_id. Logical key is series_id, period_start, period_end and source_release_id including null. Contains value_native, exact numeric value, original label, status, availability precision, flags, attributes, raw hash and run. The same date can have several real vintages. |
| latest_observations / series_latest | One latest eligible version per source-series period, then one latest non-null value per source series. Latest views can include provisional data and WDI estimates. Never sum ALFRED and FRED copies. |
| observed_inputs | Published, non-null, closed periods with known availability at the snapshot date only. No forecasts, estimates, provisional or partial rows. This view does not guarantee a historical information set or model suitability. |
| provider_releases / release_vintages | A release key binds source, dataset and official release or explicit cutoff. The bridge links release, series and run. Only verified identifiers or actual as-of requests appear. Missing release times stay null. |
| external_projections / external_estimates | Native observation ID, provider edition, target period, definition, status and release evidence. Outlook includes explicitly projected values and forward staff estimates with distinct record_class. The remaining unresolved IMF estimates have a separate view. No annual forecast is compared with a quarterly nowcast. |
| derived_observations / derived_lineage | Derived ID hashes parent IDs, transformation version and derived series. Keys retain the cutoff. Each lineage edge points to one source or intermediate observation. Availability is the latest contributing availability, preserving precision. |
| cpi_weights | Weight ID binds category series, reference month and release. Geography, sector, category, base, precision and validity are explicit. Only January and November 2026 Combined Indian weights are supported, each restricted to its own reference month. No extrapolation or complete-basket claim. |
| ingestion_runs / retrievals | Run ID and run ID plus ordinal. Includes rejected attempts and empty runs. Retrieval links may repeat across runs sharing a response. |
| source_quality / quality_events / quarantine | Per-series coverage and warnings, per-event diagnostics and excluded records with native label, value, run, hash and reason. Refer to [optional gaps](../reports/04_optional_gaps.csv) for selections without standalone native observations. |

## Economic rules

Values use decimal(38,18) alongside original strings, nulls and missing tokens. Grouping commas are removed only for numeric parsing. All approved native scales already agree with the registered units. The scale exponent is descriptive. GDP in INR crore stays in crore. A US percentage quoted as 5 stays 5, and a rate increase from 5 to 5.25 is 0.25 percentage points. Real and nominal levels, index bases and currencies remain separate. No automatic log, rebase, splicing, resampling upwards or imputation occurs.

- US GDP periods are calendar quarters. GDPC1 is a seasonally adjusted annualized **level** in chained 2017 dollars. A quarterly ratio is a simple QoQ result. YoY uses the level four quarters earlier.
- Indian NAS FY t/t+1 begins in April t. Q1 is Apr–Jun, Q2 Jul–Sep. The archived release has no Q3 or Q4. WEO annual Indian labels use the same fiscal start, with fiscal inference flags carried from the edition notes where reporting months are missing. Current NAS and WEO are distinct definitions.
- WDI years are label-level comparisons. The global example lists reported 2024 labels and does not assert synchronized calendars. For stricter comparisons use calendar_aligned_annual and match comparability_key, period boundaries, release context and source notes. Exclude proxy calendars, different methodologies and unmatched bases.
- [Policy](../config/warehouse.yaml) allows growth only on named positive monthly or quarterly levels and indices. Compute 100 × (current / lag − 1) with an exact 12-month YoY lag or one month/quarter for MoM/QoQ. Both parents must share the definition, source release, methodology segment and frequency. Zero, negative, missing or incompatible inputs produce no ratio. No observation is made from a gap. Rate changes use subtraction.
- DGS2 and DGS10 monthly means summarize daily yield conditions. WTI monthly means summarize daily quoted input costs. All three use an equal-weight mean of non-missing observations. Negative WTI is legitimate and contributes to the arithmetic mean. Reported, expected weekday and valid counts are preserved. Months open at the snapshot or short of any weekday are partial, including possible market holidays. These conservative flags avoid claiming full market-calendar coverage. Only complete adjacent yield months can generate monthly percentage-point changes.
- Quality gaps count absent interior periods on the expected grid, separate from reported nulls. Annual, quarterly, monthly, weekly and half-monthly periods use their own spacing. Staleness thresholds in the policy use the end of the most recent eligible complete observation, the edition for WEO and the last reference for estimate-only series. ALFRED is snapshot-only. Daily-to-monthly coverage flags can make a derived yield appear older than the latest quote.
- Jump thresholds screen adjacent observed dates in percent or percentage points by type and cadence. Flags require review, not automatic deletion. Definition changes and explicit methodology boundaries prevent cross-regime transformations. Identical names are never a join key.

**Stopping rules.** A failed manifest, invalid type or key, invalid period structure, conflicting identity, unapproved units, broken lineage or leakage fails publication. Interpretable semantic errors such as unrecognized scope or an impossible positive-only level are quarantined with an error reason. Gaps, optional omissions, unknown adjustment, extreme changes, short histories and staleness are warnings. This phase does not infer statistical breaks or decide model readiness.
