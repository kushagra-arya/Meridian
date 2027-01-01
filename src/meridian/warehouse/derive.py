"""Exact-calendar transforms. Never treat adjacent result rows as adjacent periods."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import localcontext

from meridian.ingest.contracts import check, identity, shift_month

from . import BUILD
from .normalize import QUANTUM


def business_days(start, end):
    return sum((start + timedelta(days=i)).weekday() < 5 for i in range((end - start).days + 1))


def ratio(current, prior):
    if current is None or prior is None or current <= 0 or prior <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 48
        return ((current / prior - 1) * 100).quantize(QUANTUM)


def method_period(rules, series, start):
    return sum(start >= date.fromisoformat(label) for label in rules["breaks"].get(series, []))


def comparable(left, right, rules):
    return (
        left["series_id"] == right["series_id"]
        and left["frequency"] == right["frequency"]
        and left["definition_id"] == right["definition_id"]
        and left["source_release_id"] == right["source_release_id"]
        and all(
            x["status"] in ("published", "provisional", "derived")
            and not x["is_partial"]
            and x["value"] is not None
            for x in (left, right)
        )
        and method_period(rules, left["series_id"], left["period_start"])
        == method_period(rules, right["series_id"], right["period_start"])
    )


def registry(parent, method):
    frequency = "M" if method == "monthly_mean" else parent["frequency"]
    unit = (
        parent["canonical_unit"]
        if method == "monthly_mean"
        else "percentage points"
        if method == "change_pp"
        else "%"
    )
    definition = identity(parent["definition_id"], method, BUILD)
    return {
        **parent,
        "series_id": parent["series_id"] + "." + method,
        "indicator": parent["indicator"] + "." + method,
        "frequency": frequency,
        "parent_series_id": parent["series_id"],
        "parent_frequency": parent["frequency"],
        "is_derived": True,
        "canonical_unit": unit,
        "measure_kind": parent["measure_kind"]
        if method == "monthly_mean"
        else "percentage_point_change"
        if method == "change_pp"
        else "percent_change",
        "currency": parent["currency"] if method == "monthly_mean" else None,
        "scale": parent["scale"] if method == "monthly_mean" else 0,
        "definition_id": definition,
        "comparability_key": identity(parent["comparability_key"], method, BUILD),
        "metadata_version": definition,
        "transformation": method,
        "transformation_version": BUILD,
        "seasonal_adjustment": (
            "SA level ratio, not annualized"
            if parent["seasonal_adjustment"] == "SAAR" and method in ("yoy", "qoq")
            else parent["seasonal_adjustment"]
        ),
    }


def derived_row(parent, method, inputs, value, partial=False, expected=None, flags=()):
    check(inputs)
    recent = inputs[-1]
    reg = registry(parent, method)
    begin = recent["period_start"]
    end = recent["period_end"]
    if method == "monthly_mean":
        begin = begin.replace(day=1)
        end = shift_month(begin, 1) - timedelta(days=1)
    # Date-only release dates stay date-only. Do not invent midnight UTC.
    precise = {x["availability_precision"] for x in inputs}
    check(len(precise) == 1, "mixed availability precision")
    availability = next(iter(precise))
    candidates = [x["available_at"] for x in inputs]
    available = (
        max(candidates, key=datetime.fromisoformat) if availability == "timestamp" else max(candidates)
    )
    ids = [x["observation_id"] for x in inputs]
    status = (
        "missing"
        if value is None
        else "provisional"
        if any(x["status"] == "provisional" for x in inputs)
        else "derived"
    )
    row = {
        "observation_id": identity(reg["series_id"], BUILD, ids),
        "series_id": reg["series_id"],
        "country_iso3": reg["country_iso3"],
        "source": reg["source"],
        "indicator": reg["indicator"],
        "frequency": reg["frequency"],
        "period_start": begin,
        "period_end": end,
        "value": value,
        "canonical_unit": reg["canonical_unit"],
        "parent_series_id": parent["series_id"],
        "parent_frequency": parent["frequency"],
        "parent_ids": ids,
        "source_release_id": recent["source_release_id"],
        "definition_id": reg["definition_id"],
        "available_at": available,
        "availability_precision": availability,
        "status": status,
        "is_partial": partial,
        "quality_flags": list(flags),
        "calculation": method,
        "transformation_version": BUILD,
        "expected_days": expected,
        "reported_days": len(inputs) if expected else None,
        "valid_days": sum(x["value"] is not None for x in inputs) if expected else None,
    }
    return reg, row


def monthly(parent, inputs, as_at):
    start = inputs[0]["period_start"].replace(day=1)
    end = shift_month(start, 1) - timedelta(days=1)
    check(
        all(
            start <= x["period_start"] <= end
            and x["definition_id"] == parent["definition_id"]
            and x["frequency"] == "D"
            for x in inputs
        )
    )
    expected = business_days(start, end)
    valid = [x["value"] for x in inputs if x["value"] is not None]
    flags = []
    if end > as_at:
        flags.append("open_month")
    if len(inputs) < expected:
        flags.append("weekday_rows_short")
    if len(valid) < expected:
        flags.append("incomplete_weekday_coverage")
    if not valid:
        flags.append("no_valid_days")
    with localcontext() as ctx:
        ctx.prec = 48
        mean = (sum(valid) / len(valid)).quantize(QUANTUM) if valid else None
    return derived_row(parent, "monthly_mean", inputs, mean, bool(flags), expected, flags)


def pairs(parent, rows, rules, rate=False):
    freq = parent["frequency"]
    check(freq in ("M", "Q"))
    step = 1 if freq == "M" else 3
    methods = [("change_pp", step)] if rate else [("yoy", 12), ("mom" if step == 1 else "qoq", step)]
    known = {x["period_start"]: x for x in rows}
    check(len(known) == len(rows), "duplicate reference date inside a vintage")
    for recent in rows:
        for method, lag in methods:
            previous = known.get(shift_month(recent["period_start"], -lag))
            if not previous or not comparable(previous, recent, rules):
                continue
            value = (
                recent["value"] - previous["value"] if rate else ratio(recent["value"], previous["value"])
            )
            if value is not None:
                yield derived_row(parent, method, [previous, recent], value)


def derive(tables, rules, as_at):
    native = {r["definition_id"]: r for r in tables["series_registry"]}
    versions = {}
    groups = defaultdict(list)
    for x in tables["observations"]:
        if x["record_class"] in ("published", "provisional", "missing"):
            groups[x["definition_id"], x["source_release_id"]].append(x)

    def add(reg, row):
        versions[reg["definition_id"]] = reg
        tables["derived_observations"].append(row)

    for (definition, _), rows in sorted(groups.items(), key=lambda pair: str(pair[0])):
        rows.sort(key=lambda x: x["period_start"])
        parent = native[definition]
        src = parent["source"]
        indicator = parent["indicator"]
        if parent["series_id"] in rules["daily"]:
            check(parent["frequency"] == "D")
            grouped = defaultdict(list)
            for x in rows:
                grouped[x["period_start"].replace(day=1)].append(x)
            means = []
            for month in grouped.values():
                reg, mean = monthly(parent, month, as_at)
                mean["calculation"] = rules["daily"][parent["series_id"]]
                add(reg, mean)
                means.append(mean)
            if parent["measure_kind"] == "percent_rate":
                for pp, change in pairs(reg, means, rules, True):
                    add(pp, change)
        elif indicator in rules["growth"].get(src, []):
            check(parent["measure_kind"] in ("level", "annualised_level", "index"))
            for reg, row in pairs(parent, rows, rules):
                add(reg, row)
        elif indicator in rules["rate_changes"].get(src, []):
            check(parent["measure_kind"] == "percent_rate")
            for reg, row in pairs(parent, rows, rules, True):
                add(reg, row)
    tables["series_registry"].extend(versions.values())
