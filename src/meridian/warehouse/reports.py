"""Portable quality summaries. Query result rows stay in the ignored local directory."""

import csv
from pathlib import Path

from meridian.backfill.archive import atomic, save
from meridian.ingest.contracts import check, identity

from .catalog import EXAMPLES, SCHEMAS, VIEWS, connect

REPORTS = Path("reports")


def records(db, sql):
    cursor = db.execute(sql)
    names = [x[0] for x in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def write_csv(filename, rows, fields):
    from io import StringIO

    out = StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic(REPORTS / filename, out.getvalue().encode())


def matrix(rows, fields):
    lines = ["| " + " | ".join(fields) + " |", "|" + "---|" * len(fields)]
    for row in rows:
        lines.append("| " + " | ".join(str(row[k]) for k in fields) + " |")
    return lines


def publish_reports(folder, meta):
    sid = meta["snapshot_id"]
    with connect(folder) as db:
        coverage = records(db, "SELECT * FROM source_quality ORDER BY source,country_iso3,series_id")
        write_csv("04_coverage.csv", coverage, coverage[0].keys())
        quarantine = records(
            db,
            "SELECT series_id,reason,severity,count(*) AS records FROM quarantine GROUP BY ALL ORDER BY 1,2",
        )
        write_csv("04_quarantine_summary.csv", quarantine, ["series_id", "reason", "severity", "records"])
        events = records(db, "SELECT * FROM quality_events ORDER BY series_id,code,period_start")
        write_csv(
            "04_quality_events.csv",
            events,
            ["series_id", "period_start", "observation_id", "severity", "code", "detail"],
        )
        write_csv(
            "04_optional_gaps.csv",
            [row for row in events if row["code"] == "catalogue_only"],
            ["series_id", "period_start", "observation_id", "severity", "code", "detail"],
        )
        registry = records(db, "SELECT * FROM series_registry ORDER BY series_id,metadata_version")
        columns = {name: records(db, f"DESCRIBE {name}") for name in [*SCHEMAS, *VIEWS]}
        dictionary = {
            "snapshot_id": sid,
            "version": meta["version"],
            "schemas": columns,
            "registry_versions": registry,
            "view_sql": VIEWS,
        }
        save(REPORTS / "04_data_dictionary.json", dictionary)
        results = {name: records(db, sql) for name, sql in EXAMPLES.items()}
        check(all(results.values()), "no data for a required example")
        save(
            folder.parent.parent / "examples" / (sid + ".json"), {"snapshot_id": sid, "results": results}
        )
        counts = {key: len(rows) for key, rows in results.items()}
        save(
            REPORTS / "04_query_checks.json",
            {
                "snapshot_id": sid,
                "examples": {
                    name: {"sql": sql, "rows": counts[name], "result_hash": identity(results[name])}
                    for name, sql in EXAMPLES.items()
                },
            },
        )
        countries = records(
            db,
            """
            WITH a AS (SELECT country_iso3, count(*) AS native_rows, count(distinct series_id) AS native_series,
              count(*) FILTER(WHERE value IS NULL) AS missing,
              count(*) FILTER(WHERE is_external_projection) AS outlook,
              count(*) FILTER(WHERE source='wdi') AS wdi,
              count(*) FILTER(WHERE source='imf') AS weo,
              count(*) FILTER(WHERE source='oecd') AS oecd,
              count(*) FILTER(WHERE source IN ('fred','alfred')) AS us_routes,
              count(*) FILTER(WHERE source IN ('mospi','mospi-release','rbi')) AS india_routes
              FROM observations GROUP BY country_iso3),
            d AS (SELECT country_iso3,count(*) AS derived_rows FROM derived_observations GROUP BY country_iso3)
            SELECT a.*,coalesce(d.derived_rows,0) AS derived_rows FROM a LEFT JOIN d USING(country_iso3)
            ORDER BY country_iso3""",
        )
        sources = records(
            db,
            """
            SELECT source, count(distinct series_id) AS series, count(*) AS native_rows,
              count(*) FILTER(WHERE value IS NULL) AS missing,
              min(period_start) FILTER(WHERE value IS NOT NULL) AS first_start,
              max(period_start) FILTER(WHERE value IS NOT NULL) AS last_start,
              count(*) FILTER(WHERE is_external_projection) AS outlook
            FROM observations GROUP BY source ORDER BY source""",
        )
        write_csv("04_country_coverage.csv", countries, countries[0].keys())
        issues = records(
            db,
            "SELECT code,count(*) AS flags,count(distinct series_id) AS series FROM quality_events GROUP BY 1 ORDER BY 1",
        )
        sizes = {name: info["rows"] for name, info in meta["tables"].items()}
        derived = records(
            db,
            """SELECT calculation,count(*) AS result_rows,
              count(*) FILTER(WHERE is_partial) AS partial_rows FROM derived_observations GROUP BY 1 ORDER BY 1""",
        )
        classes = records(
            db, "SELECT record_class, count(*) AS rows FROM observations GROUP BY 1 ORDER BY 1"
        )
        unavailable = records(
            db, "SELECT DISTINCT series_id FROM source_quality WHERE stale_status='stale' ORDER BY 1"
        )
        input_total = sum(s["native_rows"] for s in countries) + sum(q["records"] for q in quarantine)
        summary = {
            "snapshot_id": sid,
            "as_of": meta["as_of"],
            "tables": sizes,
            "views": meta["view_counts"],
            "country": countries,
            "sources": sources,
            "classes": classes,
            "quality": issues,
            "derived": derived,
            "stale": unavailable,
            "quarantine": quarantine,
            "queries": counts,
            "official_checks": meta["official_checks"],
            "matched_raw": meta["matched_raw"],
            "input_rows": input_total,
        }
        save(REPORTS / "04_quality.json", summary)
    lines = [
        "# 04 · Warehouse quality",
        "",
        f"Snapshot `{sid}`. Review date {meta['as_of']}.",
        "",
        (
            f"**{sizes['observations']:,} source rows, {sizes['derived_observations']:,} derived rows, "
            f"{sizes['quarantine']:,} quarantined.** The archive contained {input_total:,} observations. "
            f"{sum(meta['matched_raw'].values()):,} labels and native values were independently matched against retained response bodies. "
            "MoSPI and RBI use verified parsed bundles. Their original files were excluded from retention."
        ),
        "",
        (
            f"The observed-only view has {meta['view_counts']['observed_inputs']:,} records. "
            f"Separate views expose {meta['view_counts']['external_projections']:,} outlook rows and "
            f"{meta['view_counts']['external_estimates']:,} unresolved in-period IMF estimates. "
            "They are excluded from observed inputs. Latest revised history is not an as-of backtest."
        ),
        "",
        "## Economic coverage",
        "",
        (
            "Counts include ALFRED vintage copies and native missing markers. A zero indicates no archived rows on that route. "
            "Outlook is a subset of WEO. Derived rows are separate."
        ),
        "",
        *matrix(countries, list(countries[0])),
        "",
        "### Sources",
        "",
        *matrix(sources, list(sources[0])),
        "",
        (
            "Period starts follow the source calendars. The first US credit week ends in January 2000. "
            "WEO's India label 2031 starts in April. WDI is comparable here by year label only. "
            "India's CPI Back, food and rebased indices are distinct, and NAS contains Q1 and Q2 only in three fiscal years. "
            "RBI data are sparse manual entries. No older WEO editions or complete CPI baskets were available."
        ),
        "",
        "## Row counts",
        "",
        "| Parquet table or SQL view | Records |",
        "|---|---:|",
        *[f"| {name} | {count:,} |" for name, count in {**sizes, **meta["view_counts"]}.items()],
        "",
        (
            "The registry key includes metadata version. Use current_series for one row per ID. "
            "Each daily mean counts reported and non-missing weekdays. Any weekday shortfall, including possible market holidays, "
            "marks a partial month. No values were filled."
        ),
        "",
        *matrix(derived, list(derived[0])),
        "",
        "## Quality findings",
        "",
        (
            "The [optional coverage list](04_optional_gaps.csv) accounts for catalogue entries without native "
            "observation series. It includes three weights represented separately as release metadata."
        ),
        "",
        *matrix(issues, list(issues[0])),
        "",
        (
            f"**{len(unavailable)} series flagged stale**, including derived series. "
            "Thresholds are review triggers, not verified publication schedules. Gap counts measure missing calendar slots "
            "inside the observed span. A jump is a request to review the original, not an established structural break. "
            "The April 2020 negative oil price was retained. No price logs or growth were taken from it."
        ),
        "",
        (
            "Fatal checks stop publication for broken manifests, key collisions, type or unit corruption, "
            "broken lineage and forecast leakage. Semantic errors are isolated with native labels and reasons. "
            "Warnings preserve observations. An empty quarantine CSV contains headers only."
        ),
        "",
        (
            "See [coverage](04_coverage.csv), [quality events](04_quality_events.csv), "
            "[quarantine counts](04_quarantine_summary.csv), [data dictionary](04_data_dictionary.json) and "
            "[schema and rules](../docs/WAREHOUSE.md)."
        ),
        "",
        "## Official checks",
        "",
        (
            "Manual reference readings checked against the native series on 2026-12-27 UTC. "
            "All include a date, definition and unit. The separate [bounded API check](04_provider_check.json) records its own timestamp and snapshot."
        ),
        "",
    ]
    lines.extend(
        f"- [{x['series_id']}, {x['period']}]({x['url']}) matched {x['expected']}. {x['definition']}."
        for x in meta["official_checks"]
    )
    lines.extend(
        [
            "",
            (
                "The [example queries](04_query_checks.json) were run on a new read-only connection. "
                "Their local result rows are stored under data/warehouse/examples. See the [repeat-build check](04_rebuild.json) for byte comparison."
            ),
        ]
    )
    atomic(REPORTS / "04_data_quality.md", ("\n".join(lines) + "\n").encode("utf8"))
    return summary
