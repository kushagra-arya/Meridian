"""Measure cadence, operational freshness, distinct vintages and possible breaks."""

from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise

from meridian.ingest.contracts import check

from .derive import business_days, method_period


def expected_between(start, end, frequency):
    if frequency == "D":
        return business_days(start, end)
    if frequency == "W":
        return (end - start).days // 7 + 1
    months = (end.year - start.year) * 12 + end.month - start.month
    if frequency == "fortnightly":
        # The two WSS snapshots use half-month reference dates.
        return 2 * months + int(end.day > 15) - int(start.day > 15) + 1
    return months // {"A": 12, "M": 1, "Q": 3}[frequency] + 1


def change(prev, current, kind, frequency, rules):
    if prev is None or current is None:
        return False
    if kind in ("percent_rate", "percent_change", "percent_of_gdp"):
        return abs(current - prev) > rules["jump_points"][frequency]
    if kind == "signed_level" and prev * current <= 0 and prev != current:
        return True
    return prev != 0 and abs(current - prev) * 100 > abs(prev) * rules["jump_percent"][frequency]


def evaluate(tables, rules, as_at):
    regs = defaultdict(list)
    groups = defaultdict(list)
    links = defaultdict(set)
    quarantine = Counter(x["series_id"] for x in tables["quarantine"])
    for item in tables["series_registry"]:
        regs[item["series_id"]].append(item)
        if item["parent_series_id"]:
            links[item["parent_series_id"]].add(item["transformation"])
    for name in ("observations", "derived_observations"):
        for x in tables[name]:
            groups[x["series_id"]].append(x)
    for sid, definitions in sorted(regs.items()):
        rows = groups[sid]
        reg = definitions[0]
        src = reg["source"]
        frequency = reg["frequency"]
        derived = reg["is_derived"]
        unique_defs = {d["definition_id"] for d in definitions}
        units = {d["canonical_unit"] for d in definitions}
        consistent = len(units) == 1 and all(x["canonical_unit"] in units for x in rows)
        check(consistent, "unit drift")

        def event(code, detail, row=None, sid=sid):
            tables["quality_events"].append(
                {
                    "series_id": sid,
                    "period_start": row["period_start"] if row else None,
                    "observation_id": row["observation_id"] if row else None,
                    "severity": "warning",
                    "code": code,
                    "detail": detail,
                }
            )

        keys = set()
        latest = {}
        for row in rows:
            key = (row["period_start"], row["source_release_id"])
            check(key not in keys, "duplicate economic key")
            keys.add(key)
            old = latest.get(row["period_start"])
            if not old or rank(row) > rank(old):
                latest[row["period_start"]] = row
        points = sorted(latest)
        expected = expected_between(points[0], points[-1], frequency) if points else 0
        gaps = max(0, expected - len(points))
        if gaps:
            event("cadence_gap", f"{gaps} unreported slots inside the observed span")
        if len(unique_defs) > 1:
            event("definition_change", "Inspect definitions separately before comparison")
        if len(definitions) > len(unique_defs):
            event(
                "release_metadata_change", "Release references changed with the same economic definition"
            )
        breaks = 0
        jumps = 0
        for a, b in pairwise(points):
            prev, current = latest[a], latest[b]
            if prev["definition_id"] != current["definition_id"] or method_period(
                rules, sid, a
            ) != method_period(rules, sid, b):
                breaks += 1
                event("definition_boundary", "Derivations cannot cross this boundary", current)
                continue
            if expected_between(a, b, frequency) != 2 or derived:
                continue
            if change(prev["value"], current["value"], reg["measure_kind"], frequency, rules):
                jumps += 1
                current["quality_flags"].append("jump_review")
                event(
                    "jump_review",
                    f"Review adjacent {frequency} change from {a}, original value retained",
                    current,
                )
        for x in rows:
            if "nonpositive_oil_no_log" in x["quality_flags"]:
                event("nonpositive_oil", "Signed price retained. No log or ratio calculation.", x)
            if "provider_footnote" in x["quality_flags"]:
                event("provider_footnote", "Check the provider's exceptional status marker", x)
        observed = [x for x in rows if x["value"] is not None]
        valid = [
            x
            for x in observed
            if not x.get("is_external_projection", False)
            and x["period_end"] <= as_at
            and not x["is_partial"]
            and x["status"] in ("published", "provisional", "derived")
        ]
        latest_actual = max((x["period_end"] for x in valid), default=None)
        # Staleness is descriptive. Use the provider release date for outlook editions.
        anchor = latest_actual
        if src == "imf":
            anchor = max(
                (
                    date.fromisoformat(x["source_published_at"][:10])
                    for x in observed
                    if x.get("source_published_at")
                ),
                default=None,
            )
        elif not valid and observed and all(x["status"] == "estimate" for x in observed):
            anchor = max(x["period_end"] for x in observed)
        age = (as_at - anchor).days if anchor else None
        threshold = rules["stale_days"].get(src, {}).get(frequency)
        if src == "alfred":
            stale = "snapshot_only"
        elif age is None or threshold is None:
            stale = "unknown"
        else:
            stale = "stale" if age > threshold else "within_window"
        if stale == "stale":
            event("stale", f"{age} days since reference, review threshold {threshold}")
        count_partial = sum(x["is_partial"] for x in rows)
        nulls = len(rows) - len(observed)
        if nulls:
            event("native_missing" if not derived else "derived_missing", f"{nulls} null observations")
        if count_partial:
            event("partial_intervals", f"{count_partial} incomplete months")
        if len(points) < 12:
            event("short_history", f"Only {len(points)} distinct reference periods")
        if src == "imf" and any("projection_split_unconfirmed" in x["quality_flags"] for x in rows):
            event("estimate_boundary", "Unresolved staff estimate split. Keep outside observed inputs.")
        if src == "wdi":
            event("year_label", "National period unverified. Compare year labels only.")
        if not derived and reg["seasonal_adjustment"] == "unknown":
            event("adjustment_unknown", "Preserve source series, no assumed adjustment")
        has_warnings = any(e["series_id"] == sid for e in tables["quality_events"])
        revisions = {
            "alfred": "as_of_samples",
            "imf": "edition_only",
            "mospi-release": "dated_statement",
            "rbi": "dated_extract",
        }.get(src, "local_first_seen")
        if derived:
            revisions = "inherits_parent"
        tables["source_quality"].append(
            {
                "series_id": sid,
                "country_iso3": reg["country_iso3"],
                "source": src,
                "frequency": frequency,
                "is_derived": derived,
                "rows": len(rows),
                "distinct_periods": len(points),
                "non_null": len(observed),
                "nulls": nulls,
                "duplicate_keys": len(rows) - len(keys),
                "gaps": gaps,
                "expected_slots": expected,
                "partial_periods": count_partial,
                "first_period": min((x["period_start"] for x in observed), default=None),
                "latest_period": max((x["period_start"] for x in observed), default=None),
                "latest_realized": latest_actual,
                "age_days": age,
                "stale_after_days": threshold,
                "stale_status": stale,
                "revision_eligibility": revisions,
                "unit_consistent": consistent,
                "definitions": len(unique_defs),
                "jump_flags": jumps,
                "apparent_breaks": breaks,
                "derivation_eligibility": ",".join(sorted(links[sid])) or "no_supported_pairs_or_rule",
                "quarantine_count": quarantine[sid],
                "severity": "error" if quarantine[sid] else "warning" if has_warnings else "pass",
            }
        )


def rank(row):
    return (row.get("available_at") or "", row.get("source_release_id") or "", row["observation_id"])
