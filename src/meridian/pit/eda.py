"""Descriptive diagnostics only. No fitting or outcome-based predictor selection."""

from collections import Counter
from datetime import date
from pathlib import Path
from statistics import correlation

from meridian.backfill.archive import atomic, read
from meridian.backfill.plan import csv_bytes
from meridian.ingest.contracts import shift_month
from meridian.warehouse.build import resolve
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .readiness import exact_yoy


def correlations(h):
    jobs = exact_yoy(h.latest("fred.USA.nonfarm_payrolls"))
    ip = exact_yoy(h.latest("fred.USA.industrial_production"))
    gdp = exact_yoy(h.latest("fred.USA.real_gdp"))
    inflation = exact_yoy(h.latest("fred.USA.cpi_headline"))
    rate = {p.period_start: p.value for p in h.latest("fred.USA.effective_funds")}
    core = []
    # Use the previous quarter's closing month. These are descriptive revised series.
    for left, right, x, y, lag in [
        ("GDP YoY", "payroll YoY", gdp, jobs, -1),
        ("GDP YoY", "IP YoY", gdp, ip, -1),
        ("GDP YoY", "effective funds", gdp, rate, -1),
        ("payroll YoY", "IP YoY", jobs, ip, 0),
        ("payroll YoY", "effective funds", jobs, rate, 0),
        ("CPI YoY", "effective funds", inflation, rate, -1),
    ]:
        pairs = [
            (d, float(x[d]), float(y[shift_month(d, lag)])) for d in sorted(x) if shift_month(d, lag) in y
        ]
        if len(pairs) < 3:
            continue
        dates, a, b = zip(*pairs)
        core.append(
            {
                "left": left,
                "right": right,
                "months_from_left_start": lag,
                "start": dates[0],
                "end": dates[-1],
                "n": len(a),
                "pearson": round(correlation(a, b), 4),
            }
        )
    return core


def describe(h, folder):
    path, meta = resolve()
    with connect(path) as db:
        stats = records(
            db,
            """
          WITH summary AS (
            SELECT series_id,count(*) AS rows_seen,count(value) AS valid,
              count(*)-count(value) AS nulls,min(period_start) FILTER (WHERE value IS NOT NULL) AS first_period,
              max(period_end) FILTER (WHERE value IS NOT NULL) AS last_period,
              max(period_end) FILTER (WHERE value IS NOT NULL AND record_class='published') AS latest_published_end,
              min(value) AS minimum,quantile_cont(value,0.25) AS p25,median(value) AS median,
              avg(value) AS mean,stddev_samp(value) AS sample_sd,quantile_cont(value,0.75) AS p75,max(value) AS maximum
            FROM latest_observations GROUP BY 1)
          SELECT r.series_id,r.country_iso3,r.source,r.indicator,r.frequency,r.canonical_unit,r.base_year,
                 r.seasonal_adjustment,r.period_convention,r.provider_dataset,
                 s.* EXCLUDE(series_id),q.gaps,q.age_days,q.stale_after_days,q.stale_status,
                 q.jump_flags,q.apparent_breaks,q.revision_eligibility
          FROM current_series r JOIN source_quality q USING(series_id)
          LEFT JOIN summary s USING(series_id) WHERE NOT r.is_derived ORDER BY r.series_id""",
        )
        extremes = records(
            db,
            """SELECT e.series_id,e.period_start,e.code,o.value,o.canonical_unit,o.period_label_native
             FROM quality_events e JOIN observations o USING(observation_id)
             WHERE e.code IN ('jump_review','provider_footnote','nonpositive_oil')
             AND NOT o.is_external_projection AND o.record_class!='staff_estimate'
             ORDER BY e.series_id,e.period_start""",
        )
        breaks = records(
            db,
            """SELECT source,indicator,base_year,frequency,count(distinct definition_id) AS definitions,
                    min(period_start) AS first_period,max(period_end) AS last_period FROM
                    (SELECT o.source,o.indicator,r.base_year,o.frequency,o.definition_id,o.period_start,o.period_end
                     FROM latest_observations o JOIN series_registry r USING(series_id,metadata_version)
                     WHERE o.source LIKE 'mospi%') GROUP BY ALL ORDER BY 1,2""",
        )
        weights = records(
            db,
            """SELECT reference_period, valid_from,valid_to,sector,base_year,
                    count(distinct category_code) AS covered_divisions,sum(weight_percent) AS share
                    FROM cpi_weights GROUP BY ALL ORDER BY valid_from""",
        )
        release_checks = records(
            db,
            """SELECT series_id, count(distinct source_release_id) AS snapshots,
                    count(distinct period_start) AS periods, count(*) AS snapshot_rows,
                    min(source_release_id) AS first_cutoff,max(source_release_id) AS last_cutoff
                    FROM observations WHERE source='alfred' GROUP BY 1 ORDER BY 1""",
        )
    ev = {x["id"]: x for x in read(Path("reports/audit_evidence.json"))}
    at = date.fromisoformat(meta["as_of"])
    for row in stats:
        row.update(next_scheduled=None, schedule_source=None, schedule_status="unknown")
        for item in h.policy["calendar"]:
            if (
                row["source"] == item["source"]
                and row["indicator"] in item["indicators"]
                and date.fromisoformat(item["next"]) > at
            ):
                url = item["url"] if "url" in item else ev[item["receipt"]]["url"]
                row.update(
                    next_scheduled=item["next"],
                    schedule_source=url,
                    schedule_status=item.get("qualification", "scheduled"),
                )
    corr = correlations(h)
    for name, rows in (
        ("series_eda", stats),
        ("correlations", corr),
        ("outliers", extremes),
        ("india_bases", breaks),
        ("weights", weights),
        ("vintage_panels", release_checks),
    ):
        if rows:
            atomic(folder / f"05_{name}.csv", csv_bytes(rows))
    cols = {row["series_id"]: row for row in stats}

    def fmt(n):
        return "—" if n is None else f"{n:,.3f}"

    lines = [
        "# 05 · Descriptive data audit",
        "",
        (
            f"Warehouse review date {at}. One latest eligible row per native series and reference period. "
            "WDI estimates and provisional statements retain their status in the warehouse. IMF staff estimates and projections are excluded from these distributions. FRED and ALFRED are separate routes."
        ),
        "",
        (
            f"{len(stats)} native series. {sum(s['rows_seen'] for s in stats):,} latest rows, "
            f"{sum(s['nulls'] for s in stats):,} explicit nulls and {sum(s['gaps'] for s in stats):,} absent interior slots. "
            "Counts differ from the raw vintage archive because duplicate snapshots are excluded here."
        ),
        "",
        "| Series | Unit | Valid | Null | Min | Median | Max | Latest reference end | Next scheduled |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for sid in (
        "fred.USA.real_gdp",
        "fred.USA.cpi_headline",
        "fred.USA.unemployment",
        "fred.USA.industrial_production",
        "fred.USA.wti_spot",
        "mospi-release.IND.real_gdp",
        "mospi-release.IND.cpi_headline",
        "mospi-release.IND.iip_overall",
        "rbi.IND.repo_week_end",
    ):
        if sid not in cols:
            continue
        r = cols[sid]
        release = f"[{r['next_scheduled']}]({r['schedule_source']})" if r["next_scheduled"] else "unknown"
        lines.append(
            f"| {sid} | {r['canonical_unit']} | {r['valid']} | {r['nulls']} | {fmt(r['minimum'])} | {fmt(r['median'])} | {fmt(r['maximum'])} | {r['last_period']} | {release} |"
        )
    freshness = Counter(s["stale_status"] for s in stats)
    lines += [
        "",
        "## Freshness and comparability",
        "",
        (
            f"{freshness['stale']} stale, {freshness['within_window']} within the review window, "
            f"{freshness['snapshot_only']} snapshot-only. {sum(s['next_scheduled'] is None for s in stats)} have unknown schedules. "
            "Schedules refer to the original statistical release, not guaranteed provider ingestion. India CPI may move to the next working day. No schedule date is used to assign availability."
        ),
        "",
        (
            "The [series profile](05_series_eda.csv) includes last published reference end separately from the last non-null period, moments, cadence gaps, thresholds and calendar evidence. "
            "See [alert rows](05_outliers.csv). "
            f"{sum(s['jump_flags'] for s in stats)} jump reviews are screening flags. "
            "Negative April 2020 WTI is retained. October 2025 US CPI and unemployment have explicit missing values. The CPI gap also invalidates October 2026 YoY. No statistical break test was run."
        ),
        "",
        (
            "The [Indian base inventory](05_india_bases.csv) keeps CPI 2012 and 2024, IIP 2011–12 and 2022–23, and NAS FY2022–23 separate. "
            "Food prices, mining and rebased headline totals are different concepts. The two [weight snapshots](05_weights.csv) are incomplete. No category weights were carried backward."
        ),
        "",
        "## Prespecified descriptive correlations",
        "",
        (
            "Latest-revised US pairs. GDP uses the previous quarter's last month. Monthly pairs use the indicated reference offset. "
            "Pearson correlations use complete pairs only, with no interpolation. They are descriptive, sensitive to pandemic observations and serial dependence, and do not establish causation. No feature or hyperparameter was selected from them."
        ),
        "",
        "| Left | Right | Offset (months) | Pairs | r |",
        "|---|---|---:|---:|---:|",
    ]
    lines.extend(
        f"| {r['left']} | {r['right']} | {r['months_from_left_start']} | {r['n']} | {r['pearson']:.3f} |"
        for r in corr
    )
    atomic(folder / "05_eda.md", ("\n".join(lines) + "\n").encode())
    return weights, release_checks
