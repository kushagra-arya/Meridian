"""DuckDB is disposable. Only views over the selected Parquet snapshot are persisted."""

from contextlib import contextmanager
from pathlib import Path

import duckdb

from meridian.ingest.contracts import check

from .tables import SCHEMAS

VIEWS = {
    "current_series": """
        SELECT * FROM series_registry
        QUALIFY row_number() OVER (PARTITION BY series_id
          ORDER BY release_metadata DESC NULLS LAST, metadata_version DESC)=1""",
    "external_projections": """
        SELECT o.*, r.provider, r.provider_dataset, r.provider_series_id, r.period_convention,
               r.price_basis, r.base_year, r.seasonal_adjustment,
               o.source_release_id AS edition, o.period_start AS target_start, o.period_end AS target_end
        FROM observations o JOIN series_registry r USING(series_id,metadata_version)
        WHERE o.is_external_projection""",
    "external_estimates": "SELECT * FROM observations WHERE record_class='staff_estimate'",
    "latest_observations": """
        SELECT * FROM observations WHERE NOT is_external_projection
        AND record_class IN ('published','provisional','missing','estimate')
        QUALIFY row_number() OVER(PARTITION BY series_id, period_start, period_end
            ORDER BY available_at DESC NULLS LAST, retrieved_at DESC, observation_id DESC)=1""",
    "series_latest": """
        SELECT * FROM latest_observations WHERE value IS NOT NULL
        QUALIFY row_number() OVER(PARTITION BY series_id ORDER BY period_end DESC)=1""",
    "observed_inputs": """
        SELECT * FROM latest_observations
        WHERE record_class='published' AND status='published'
          AND NOT is_external_projection AND NOT is_partial AND value IS NOT NULL
          AND period_end <= snapshot_day() AND available_at IS NOT NULL
          AND CAST(left(available_at,10) AS DATE) <= snapshot_day()""",
    "derived_lineage": """
        SELECT observation_id,series_id,unnest(parent_ids) AS parent_id, calculation,transformation_version
        FROM derived_observations""",
    "calendar_aligned_annual": """
        SELECT o.*, r.comparability_key, r.period_convention, r.price_basis, r.base_year
        FROM observed_inputs o JOIN series_registry r USING(series_id,metadata_version)
        WHERE o.frequency='A' AND r.period_convention='January/December'
          AND NOT list_contains(o.quality_flags,'reporting_months_absent')""",
}

EXAMPLES = {
    "global": """SELECT country_iso3,period_label_native AS year_label, value,canonical_unit,
                    'WDI annual labels, national calendars unverified' AS comparison_scope
             FROM latest_observations WHERE source='wdi' AND indicator='real_gdp_growth'
               AND frequency='A' AND period_label_native='2024' ORDER BY country_iso3""",
    "us": """SELECT series_id,period_label_native,value,canonical_unit,status
         FROM series_latest WHERE source='fred' ORDER BY series_id""",
    "india": """SELECT series_id, period_label_native,value,canonical_unit,status
            FROM series_latest WHERE country_iso3='IND' AND source IN ('mospi','mospi-release','rbi')
            ORDER BY series_id""",
    "metadata": """SELECT series_id,provider_series_id,frequency,canonical_unit,scale,
               seasonal_adjustment,price_basis,base_year,period_convention
               FROM current_series WHERE indicator='real_gdp' AND source IN ('fred','mospi-release')
               ORDER BY series_id""",
    "cpi": """SELECT o.series_id,o.period_label_native,o.value AS cpi_index,w.category_code,
          w.weight_percent,w.valid_from,w.valid_to,w.vintage
          FROM observations o JOIN cpi_weights w ON o.series_id=w.series_id
          AND o.source_release_id=w.source_release_id AND o.period_start BETWEEN w.valid_from AND w.valid_to
          ORDER BY o.period_start,w.category_code""",
    "outlook": """SELECT country_iso3,edition,period_label_native, target_start, target_end,
             value,canonical_unit,record_class FROM external_projections
             WHERE indicator='real_gdp_growth' AND period_label_native='2027'
             ORDER BY country_iso3""",
    "changes": """SELECT series_id,period_start,period_end,value,canonical_unit,calculation
          FROM derived_observations WHERE series_id IN ('fred.USA.real_gdp.yoy','mospi-release.IND.real_gdp.yoy')
          QUALIFY row_number() OVER(PARTITION BY series_id ORDER BY period_end DESC)=1 ORDER BY series_id""",
    "counts": """SELECT country_iso3,count(*) AS native_rows,count(value) AS numeric_rows,
             count(*) FILTER(WHERE is_external_projection) AS outlook_rows,
             count(DISTINCT series_id) AS native_series FROM observations GROUP BY 1 ORDER BY 1""",
}


def parquet_uri(folder, name):
    return (folder / f"{name}.parquet").as_posix().replace("'", "''")


def define_views(con, folder, as_at):
    con.execute(f"CREATE MACRO snapshot_day() AS DATE '{as_at.isoformat()}'")
    for name in SCHEMAS:
        uri = parquet_uri(folder, name)
        con.execute(
            f"""CREATE VIEW "{name}" AS SELECT * FROM read_parquet('{uri}', hive_partitioning=false)"""
        )
    for name, sql in VIEWS.items():
        con.execute(f'CREATE VIEW "{name}" AS ' + sql)


def create_catalog(path, folder, as_at):
    with duckdb.connect(str(path)) as con:
        con.execute("SET threads=1")
        define_views(con, folder.resolve(), as_at)
        con.execute("CHECKPOINT")


def restrict_connection(con, folder):
    con.execute("SET threads=1")
    con.execute("SET TimeZone='UTC'")
    files = [(folder / f"{name}.parquet").as_posix() for name in SCHEMAS]
    con.execute("SET allowed_paths = ?", [files])
    con.execute("SET enable_external_access=false")
    con.execute("SET lock_configuration=true")


@contextmanager
def connect(folder):
    """A locked, read-only connection with access restricted to these Parquet files."""
    folder = Path(folder).resolve()
    with duckdb.connect(str(folder / "meridian.duckdb"), read_only=True) as con:
        restrict_connection(con, folder)
        view_sql = con.execute(
            "SELECT sql FROM duckdb_views() WHERE schema_name='main' AND view_name='observations'"
        ).fetchone()[0]
        if f"'{parquet_uri(folder, 'observations')}'" in view_sql:
            yield con
            return
        as_at = con.execute("SELECT snapshot_day()").fetchone()[0]

    # Copied catalogues still point at the original machine's absolute paths.
    # Bind the analytical views in memory without changing the archived files.
    with duckdb.connect() as con:
        restrict_connection(con, folder)
        define_views(con, folder, as_at)
        yield con


def verify_sql(con, counts, superseded=0):
    for name in SCHEMAS:
        check(con.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] == counts[name], name)
    checks = {
        "unique observation identity": """SELECT 1 FROM (
                 SELECT observation_id FROM observations UNION ALL SELECT observation_id FROM derived_observations)
                 GROUP BY observation_id HAVING count(*)>1""",
        "quality key": """SELECT 1 FROM current_series c FULL JOIN source_quality q USING(series_id)
                 WHERE c.series_id IS NULL OR q.series_id IS NULL OR q.duplicate_keys>0 OR NOT q.unit_consistent""",
        "weight links": """SELECT 1 FROM cpi_weights w ANTI JOIN observations o
                 ON w.series_id=o.series_id AND w.source_release_id=o.source_release_id
                 AND w.run_id=o.run_id AND w.valid_from=o.period_start AND w.valid_to=o.period_end""",
        "bad denominator": """SELECT 1 FROM derived_lineage l JOIN observations o ON l.parent_id=o.observation_id
                    WHERE l.calculation IN ('yoy','mom','qoq') AND (o.value IS NULL OR o.value<=0)""",
        "incompatible growth parents": """SELECT 1 FROM derived_lineage l JOIN observations o
                    ON l.parent_id=o.observation_id WHERE l.calculation IN ('yoy','mom','qoq')
                    GROUP BY l.observation_id HAVING count(DISTINCT o.definition_id)<>1 OR count(*)<>2""",
        "native key": """SELECT 1 FROM observations GROUP BY series_id,period_start,period_end,
                       source_release_id HAVING count(*)>1""",
        "version key": """SELECT 1 FROM series_registry GROUP BY series_id,metadata_version HAVING count(*)>1""",
        "derived key": """SELECT 1 FROM derived_observations GROUP BY series_id,period_start,source_release_id
                       HAVING count(*)>1""",
        "native registry": """SELECT 1 FROM observations o ANTI JOIN series_registry r
                           USING(series_id,metadata_version,definition_id,country_iso3,frequency,canonical_unit)""",
        "derived registry": """SELECT 1 FROM derived_observations d ANTI JOIN series_registry r
                            USING(series_id,definition_id,country_iso3,frequency,canonical_unit)""",
        "raw link": """SELECT 1 FROM observations o ANTI JOIN retrievals t USING(run_id,raw_payload_id)""",
        "release": """SELECT 1 FROM release_vintages ANTI JOIN provider_releases USING(release_key)""",
        "temporal": """SELECT 1 FROM observations WHERE period_start>period_end OR
                      (value IS NULL)<>(status='missing') OR retrieved_at<first_seen_at""",
        "latest": """SELECT 1 FROM latest_observations WHERE is_external_projection OR
                    record_class IN ('staff_estimate','projection','forward_estimate')""",
        "observed": """SELECT 1 FROM observed_inputs WHERE is_external_projection OR status!='published'
                      OR value IS NULL OR period_end>snapshot_day()""",
        "future": """SELECT 1 FROM observations WHERE source='imf' AND
                     (period_start>snapshot_day() OR status='projected') AND NOT is_external_projection""",
        "outlook": """SELECT 1 FROM external_projections WHERE source='imf'
                     AND (frequency!='A' OR edition IS NULL OR source_published_at IS NULL)""",
        "derivation": """SELECT 1 FROM derived_lineage l JOIN observations o ON l.parent_id=o.observation_id
                        WHERE o.is_external_projection OR o.record_class IN ('staff_estimate','estimate')""",
        "lineage": """SELECT 1 FROM derived_lineage l ANTI JOIN
                     (SELECT observation_id FROM observations UNION ALL SELECT observation_id FROM derived_observations)
                      x ON l.parent_id=x.observation_id""",
        "release mixing": """SELECT 1 FROM derived_lineage l JOIN derived_observations d USING(observation_id)
                       JOIN observations o ON o.observation_id=l.parent_id WHERE
                       d.source_release_id IS DISTINCT FROM o.source_release_id OR d.parent_series_id<>o.series_id""",
        "upsampling": """SELECT 1 FROM derived_observations WHERE parent_frequency='A'
                        OR (frequency<>parent_frequency AND NOT (frequency='M' AND parent_frequency='D'))""",
        "weights": """SELECT 1 FROM cpi_weights a JOIN cpi_weights b USING(series_id,base_year,sector,geography)
                     WHERE a.weight_id<>b.weight_id AND a.valid_from<=b.valid_to AND a.valid_to>=b.valid_from""",
    }
    for label, sql in checks.items():
        check(con.execute(sql + " LIMIT 1").fetchone() is None, "warehouse invariant: " + label)
    check(
        con.execute("SELECT sum(records) FROM ingestion_runs WHERE selected").fetchone()[0]
        == counts["observations"] + counts["quarantine"] + superseded,
        "input row balance",
    )
    return {name: con.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in VIEWS}
