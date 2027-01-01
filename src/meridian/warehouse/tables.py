"""Closed Parquet schemas, including typed empty tables."""

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from meridian.ingest.contracts import check

TYPES = {
    "i": pa.int64(),
    "b": pa.bool_(),
    "d": pa.date32(),
    "n": pa.decimal128(38, 18),
    "s": pa.string(),
    "ts": pa.timestamp("us", tz="UTC"),
    "list": pa.list_(pa.string()),
}


def schema(spec):
    fields = []
    for token in spec.split():
        name, _, kind = token.partition(":")
        fields.append(pa.field(name.rstrip("?"), TYPES[kind or "s"], nullable=name.endswith("?")))
    return pa.schema(fields)


SCHEMAS = {
    "series_registry": schema("""
        series_id country_iso3 indicator source provider provider_series_id provider_dataset
        frequency unit_native canonical_unit scale?:i currency? seasonal_adjustment price_basis
        base_year? period_convention measure_kind comparability_key source_url attribution
        permitted_use release_metadata? metadata_version definition_id transformation
        transformation_version is_derived:b parent_series_id? parent_frequency? methodology_epoch
    """),
    "observations": schema("""
        observation_id series_id country_iso3 source indicator frequency period_start:d period_end:d
        period_label_native value_native? value?:n unit_native canonical_unit status status_native?
        source_release_id? source_published_at? publication_precision retrieved_at:ts first_seen_at:ts
        available_at? availability_basis availability_precision raw_payload_id run_id quality_flags:list
        metadata_version definition_id attributes_json transformation_version record_class
        is_external_projection:b is_partial:b
    """),
    "derived_observations": schema("""
        observation_id series_id country_iso3 source indicator frequency period_start:d period_end:d
        value?:n canonical_unit parent_series_id parent_frequency parent_ids:list
        source_release_id? definition_id available_at? availability_precision
        status is_partial:b quality_flags:list calculation transformation_version
        expected_days?:i reported_days?:i valid_days?:i
    """),
    "provider_releases": schema("""
        release_key source provider provider_dataset source_release_id source_published_at?
        publication_precision edition? reference_url
    """),
    "release_vintages": schema("""
        release_key series_id run_id source_release_id availability_basis available_at?
        latest_provider_vintage? records:i
    """),
    "ingestion_runs": schema("""
        run_id source series_id state selected:b started_at:ts completed_at:ts
        requested_start:d requested_end:d as_of?:d records:i manifest_path manifest_hash
        schema_version:i error_code? payload_count:i
    """),
    "retrievals": schema("""
        run_id ordinal:i role request_ref status?:i attempt:i raw_payload_id? size_bytes:i
        retrieved_at:ts stored:b outcome
    """),
    "cpi_weights": schema("""
        weight_id series_id country_iso3 geography sector category category_code
        base_year vintage reference_period valid_from:d valid_to:d reference_month_only:b
        weight_percent:n precision_decimals:i source_release_id raw_payload_id run_id source_url
    """),
    "source_quality": schema("""
        series_id country_iso3 source frequency is_derived:b rows:i distinct_periods:i
        non_null:i nulls:i duplicate_keys:i gaps:i expected_slots:i partial_periods:i
        first_period?:d latest_period?:d latest_realized?:d age_days?:i stale_after_days?:i
        stale_status revision_eligibility unit_consistent:b definitions:i
        jump_flags:i apparent_breaks:i derivation_eligibility quarantine_count:i severity
    """),
    "quarantine": schema("""
        run_id series_id raw_payload_id period_label_native reason value_native? severity
    """),
    "quality_events": schema("""
        series_id period_start?:d observation_id? severity code detail
    """),
}


def write_tables(folder: Path, tables):
    check(tables.keys() == SCHEMAS.keys())
    for name, layout in SCHEMAS.items():
        rows = tables[name]
        required = [f.name for f in layout if not f.nullable]
        names = set(layout.names)
        for row in rows:
            check(
                row.keys() == names and all(row[k] is not None for k in required),
                f"invalid {name} record",
            )
        table = pa.Table.from_pylist(rows, schema=layout)
        table.validate(full=True)
        pq.write_table(
            table,
            folder / f"{name}.parquet",
            compression="zstd",
            version="2.6",
            row_group_size=65536,
            write_statistics=True,
        )
        validate_table(folder, name, len(rows))


def validate_table(folder, name, count):
    table = pq.read_table(folder / f"{name}.parquet")
    table.validate(full=True)
    check(table.schema.equals(SCHEMAS[name]) and table.num_rows == count, f"{name} schema/count mismatch")
    check(all(f.nullable or table[f.name].null_count == 0 for f in table.schema), "required null")
