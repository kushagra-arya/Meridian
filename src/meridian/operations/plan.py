"""UTC source cadence and tightly bounded lookbacks over the existing approved catalogue."""

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import yaml

from meridian.ingest.contracts import Query, check, shift_month
from meridian.scope import COUNTRIES
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .merge import signature

CONFIG = Path("config/refresh.yaml")


def settings():
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf8"))
    check(
        cfg["version"] == 1
        and 0 < cfg["max_requests"] <= 200
        and 0 < cfg["transfer_bytes"] <= 50_000_000
        and cfg["reserve_bytes"] >= 100_000_000
        and 0 < cfg["max_elapsed_minutes"] <= 30
    )
    for rule in cfg["providers"].values():
        if not rule.get("manual"):
            check(
                1 <= rule["cadence_days"] <= 180
                and all(1 <= n <= 1095 for n in rule["lookback_days"].values())
            )
    return cfg


def inventory(folder):
    with connect(folder) as db:
        latest = records(
            db,
            """SELECT q.series_id,q.frequency,q.source,q.latest_period,q.latest_realized,
                           q.stale_after_days,q.stale_status,c.indicator,c.country_iso3,c.provider_series_id
                           FROM source_quality q JOIN current_series c USING(series_id)
                           WHERE NOT q.is_derived ORDER BY q.series_id""",
        )
        first = records(
            db,
            """SELECT series_id,period_start,period_end,source_release_id,
                         value,status,status_native,metadata_version FROM observations""",
        )
    prior = {
        (r["series_id"], r["period_start"], r["period_end"], r["source_release_id"]): signature(
            r["value"], r["status"], r["status_native"], r["metadata_version"]
        )
        for r in first
    }
    return latest, prior


def window(reg, source, rule, day, info, args):
    if source == "rbi":
        start = date.fromisoformat(info["first"])
        end = day
    else:
        # ALFRED uses the previous fully closed US information day.
        end = day - timedelta(days=1) if source == "alfred" else day
        if rule.get("historical_only"):
            start = info["latest_period"]
            end = shift_month(start, 1) - timedelta(days=1)
        else:
            start = end - timedelta(days=rule["lookback_days"][reg.frequency])
            if reg.frequency == "A":
                start = start.replace(month=1, day=1)
            if reg.frequency in ("M", "Q"):
                start = start.replace(day=1)
    if source == "imf":
        end = date(info["horizon"], 12, 31)
        start = max(start, date(end.year - 7, 1, 1))
    if args.start or args.end:
        check(source != "imf", "edition windows are fixed")
        start = args.start or start
        end = args.end or end
        check(end <= day and (end - start).days <= 1096, "range exceeds the manual repair limit")
    # FRED rounds an interior start backward to the enclosing observation.
    # Never accept a value outside explicit user bounds.
    if source in {"fred", "alfred"}:
        if reg.frequency in {"M", "Q"}:
            step = 3 if reg.frequency == "Q" else 1
            anchor = date(start.year, 1 + (start.month - 1) // step * step, 1)
            start = shift_month(anchor, step) if args.start and start > anchor else anchor
        elif reg.frequency == "W":
            start += timedelta(days=(2 - start.weekday()) % 7)
        elif reg.frequency == "D":
            check((end - start).days <= 366, "daily repair window is at most one year")
    return Query(
        source=source,
        country=reg.country_iso3,
        series=reg.indicator,
        start=start,
        end=end,
        limit=500,
        as_of=day - timedelta(days=1) if source == "alfred" else None,
    )


def plan(cat, cfg, day, latest, health, args):
    groups = defaultdict(list)
    for row in latest:
        groups[row["source"]].append(row)
    policies = cfg["providers"]
    check(set(groups) <= policies.keys())
    check(not args.source or args.source in policies, "unknown source")
    check(
        not (args.series or args.country or args.file or args.start or args.end) or args.source,
        "scope options require --source",
    )
    check(not args.file or args.source == "rbi" and args.series)
    check(not (args.start or args.end) or args.series, "explicit dates require one indicator")
    check(
        not args.retry_failed or not any((args.start, args.end)),
        "a repair interval must not clear a failed source window",
    )
    tasks = []
    for source, rule in policies.items():
        if args.source and source != args.source:
            continue
        last = health.get(source, {})
        if args.retry_failed and not last.get("failed"):
            continue
        manual = rule.get("manual") and not args.file
        days = rule.get("cadence_days")
        if day.month in rule.get("release_months", []):
            days = rule["release_window_days"]
        due = not manual and (
            args.source
            or args.retry_failed
            or not last.get("last_complete")
            or (day - date.fromisoformat(last["last_complete"])).days >= days
        )
        queries = []
        for info in groups[source]:
            reg = cat.entries[info["series_id"]]
            if reg.country_iso3 not in COUNTRIES:
                continue
            if args.country and reg.country_iso3 != args.country:
                continue
            if args.series and args.series not in (reg.series_id, reg.provider_series_id, reg.indicator):
                continue
            if args.retry_failed and reg.series_id not in last.get("failed", []):
                continue
            if manual:
                continue
            if source == "rbi":
                mapping = cat.mappings[reg.series_id]
                dates = cat.evidence[mapping["receipt_id"]]["coverage"][mapping["receipt_series"]]
                info = {**info, "first": min(dates)[:7] + "-01"}
            if source == "imf":
                # The supported edition has a five-year forward tail. Allow a new
                # annual horizon only within that same contract and dataflow.
                info = {**info, "horizon": max(cat.settings.weo.horizon, day.year + 5)}
            q = window(reg, source, rule, day, info, args)
            cat.resolve(q)
            queries.append(q)
        if not manual and not queries:
            if args.source and not args.retry_failed:
                raise ValueError("no matching approved series")
            continue
        action = "manual" if manual else "due" if due else "not_due"
        tasks.append((source, action, queries))
    return tasks
