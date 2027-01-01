"""Canonical keys, native values, calendar checks and release classification."""

import json
from collections import Counter
from datetime import date
from decimal import Decimal, localcontext

from meridian.ingest.contracts import check, identity
from meridian.ingest.providers.imf import cutoff_year
from meridian.ingest.providers.mospi import MONTHS

from . import BUILD

QUANTUM = Decimal("0.000000000000000001")


def exact(value):
    with localcontext() as ctx:
        ctx.prec = 48
        num = Decimal(value.replace(",", ""))
        check(
            num.is_finite() and abs(num) < Decimal("1e20") and num == num.quantize(QUANTUM),
            "precision outside decimal contract",
        )
        return num.quantize(QUANTUM)


def measure(reg):
    if reg.unit_native.startswith("Index") or reg.canonical_unit == "index":
        return "index"
    if reg.canonical_unit == "% GDP":
        return "percent_of_gdp"
    if reg.canonical_unit in ("% annual", "% YoY"):
        return "percent_change"
    if reg.canonical_unit.startswith("%"):
        return "percent_rate"
    if reg.seasonal_adjustment == "SAAR":
        return "annualised_level"
    if reg.indicator in {"trade_balance_gs", "wti_spot", "real_exports", "real_imports"}:
        return "signed_level" if reg.indicator in {"trade_balance_gs", "wti_spot"} else "level"
    return "level"


def registered(reg, approved):
    # Native and canonical scales agree in the approved registry. No implicit multipliers.
    for key in (
        "provider",
        "source",
        "indicator",
        "country_iso3",
        "provider_series_id",
        "frequency",
        "unit_native",
        "scale",
        "currency",
        "canonical_unit",
        "seasonal_adjustment",
        "price_basis",
    ):
        check(getattr(reg, key) == getattr(approved, key), "unapproved registry change: " + key)
    if reg.source != "imf":
        check(
            reg.provider_dataset == approved.provider_dataset
            and reg.base_year == approved.base_year
            and reg.period_convention == approved.period_convention,
            "base, calendar or dataset drift",
        )
    else:
        check(
            reg.provider_dataset.split()[0] == "IMF.RES:WEO"
            and reg.period_convention in ("April/March", "January/December")
        )
    values = reg.model_dump(exclude={"schema_version"})
    kind = measure(reg)
    signature = [
        reg.provider,
        reg.provider_dataset,
        reg.indicator,
        reg.frequency,
        reg.unit_native,
        reg.scale,
        reg.currency,
        reg.canonical_unit,
        reg.seasonal_adjustment,
        reg.price_basis,
        reg.base_year,
        reg.period_convention,
        kind,
    ]
    definition = identity(reg.series_id, reg.provider_series_id, signature)
    return {
        **values,
        "definition_id": definition,
        "comparability_key": identity(signature),
        "measure_kind": kind,
        "is_derived": False,
        "parent_series_id": None,
        "parent_frequency": None,
        "transformation": "native_value_in_reported_scale",
        "transformation_version": BUILD,
        "methodology_epoch": "source_definition",
    }


def label_ok(obs, reg):
    start = obs.period_start
    native = obs.period_label_native
    if reg.source in ("fred", "alfred"):
        return native == str(obs.period_end if reg.frequency == "W" else start)
    if reg.frequency == "A":
        month = 4 if reg.period_convention == "April/March" else 1
        return native == str(start.year) and start.month == month
    if reg.source == "mospi-release" and reg.frequency == "Q":
        return (
            native == f"FY{start.year}-{(start.year + 1) % 100:02} Q{(start.month - 4) // 3 + 1}"
            and start.month in (4, 7)
        )
    if reg.source == "mospi-release" and reg.indicator.startswith("iip_"):
        return native == f"Oct {start.year}-{(start.year + 1) % 100:02}" and start.month == 10
    if reg.source.startswith("mospi"):
        return native == f"{MONTHS[start.month - 1]} {start.year}"
    if reg.frequency == "M":
        return native == start.strftime("%Y-%m")
    return native == str(obs.period_end)


def economic_error(obs, reg, mapping, number):
    if not label_ok(obs, reg):
        return "native_period_mismatch"
    a = obs.attributes
    if reg.source == "mospi":
        if reg.indicator == "iip_legacy_mining":
            if (a.get("category"), a.get("type"), a.get("base_year")) != (
                "Mining",
                "Sectoral",
                reg.base_year,
            ) or a.get("sub_category"):
                return "wrong_mining_scope"
        else:
            fields = ("baseyear", "state", "sector", "group", "subgroup")
            if "/".join(a.get(k) or "" for k in fields) != mapping["receipt_series"]:
                return "wrong_cpi_scope"
    if reg.source == "mospi-release" and a.get("selection") != mapping["receipt_series"]:
        return "unrecognised_release_group"
    if reg.source == "oecd" and (
        a.get("REF_AREA") != reg.country_iso3
        or a.get("UNIT_MULT") != "0"
        or a.get("ADJUSTMENT") != "AA"
        or a.get("MEASURE") != "LI"
        or a.get("METHODOLOGY") != "H"
    ):
        return "unknown_sdmx_key"
    if number is not None:
        if measure(reg) in ("level", "annualised_level", "index") and number <= 0:
            return "nonpositive_level"
        if reg.indicator in ("unemployment", "unemployment_ilo") and not 0 <= number <= 100:
            return "invalid_unemployment_percentage"
    return None


def classify(obs, reg, as_at):
    if obs.status == "missing":
        return "missing"
    if reg.source == "imf":
        label = int(obs.period_label_native)
        check(obs.source_release_id and obs.source_published_at, "WEO edition missing")
        issued = date.fromisoformat(obs.source_published_at[:10])
        last = cutoff_year(obs.attributes.get("latest_actual"))
        if obs.status == "published":
            check(
                last is not None and label <= last and obs.period_end <= issued,
                "WEO historical classification conflicts with release",
            )
        if obs.status == "projected":
            return "projection"
        if obs.period_start > issued or label > as_at.year:
            return "forward_estimate"
        if obs.status == "estimate":
            return "staff_estimate"
    if obs.status == "projected":
        return "projection"
    if obs.status == "estimate":
        return "estimate"
    return obs.status


def to_record(m, reg, registry, obs, number, bucket):
    version = identity(obs.slot, obs.version)
    flags = list(obs.quality_flags)
    if obs.status_native == "F*":
        flags.append("provider_footnote")
    if number is not None and number <= 0 and reg.indicator == "wti_spot":
        flags.append("nonpositive_oil_no_log")
    return {
        **obs.model_dump(exclude={"schema_version", "attributes", "quality_flags"}),
        "observation_id": version,
        "source": reg.source,
        "country_iso3": reg.country_iso3,
        "indicator": reg.indicator,
        "value": number,
        "canonical_unit": reg.canonical_unit,
        "run_id": m.run_id,
        "definition_id": registry["definition_id"],
        "quality_flags": flags,
        "attributes_json": json.dumps(obs.attributes, sort_keys=True, ensure_ascii=False),
        "transformation_version": BUILD,
        "record_class": bucket,
        "is_external_projection": bucket in ("projection", "forward_estimate"),
        "is_partial": False,
    }


def extract_weight(row, r, obs):
    attrs = obs.attributes
    weight = attrs.get("combined_weight_percent") or attrs.get("weight_rounded")
    if not weight or r.indicator == "cpi_headline":
        return None
    check(
        r.source == "mospi-release" and r.base_year == "2024" and attrs["selection"] in ("01", "04", "07")
    )
    check(0 < exact(weight) < 100)
    return {
        "weight_id": identity(r.series_id, obs.source_release_id, obs.period_start),
        "series_id": r.series_id,
        "country_iso3": r.country_iso3,
        "geography": "All India",
        "sector": "Combined",
        "category": r.indicator,
        "category_code": attrs["selection"],
        "base_year": r.base_year,
        "vintage": obs.source_published_at,
        "reference_period": obs.period_label_native,
        "valid_from": obs.period_start,
        "valid_to": obs.period_end,
        "reference_month_only": True,
        "weight_percent": exact(weight),
        "precision_decimals": len(weight.partition(".")[2]),
        "source_release_id": obs.source_release_id,
        "raw_payload_id": obs.raw_payload_id,
        "run_id": row["run_id"],
        "source_url": r.source_url,
    }


def normalize(inputs, tables, as_at):
    seen = set()
    release_rows = {}
    versions = {}
    for manifest, reg, rows in inputs.load(tables):
        ref = inputs.catalogue.entries[reg.series_id]
        item = registered(reg, ref)
        versions[reg.series_id, reg.metadata_version] = item
        mapping = inputs.catalogue.mappings[reg.series_id]
        vintages = Counter()
        for obs in rows:
            check(obs.slot not in seen, "duplicate native observation slot")
            seen.add(obs.slot)
            number = None
            if obs.status != "missing":
                number = exact(obs.value_native)
            reason = economic_error(obs, reg, mapping, number)
            if reason:
                tables["quarantine"].append(
                    {
                        "run_id": manifest.run_id,
                        "series_id": obs.series_id,
                        "raw_payload_id": obs.raw_payload_id,
                        "period_label_native": obs.period_label_native,
                        "reason": reason,
                        "value_native": obs.value_native,
                        "severity": "error",
                    }
                )
                continue
            bucket = classify(obs, reg, as_at)
            rec = to_record(manifest, reg, item, obs, number, bucket)
            if obs.source_release_id:
                key = identity(reg.source, reg.provider_dataset, obs.source_release_id)
                edition = obs.attributes.get("publication") if reg.source == "imf" else None
                release_rows.setdefault(
                    key,
                    {
                        "release_key": key,
                        "source": reg.source,
                        "provider": reg.provider,
                        "provider_dataset": reg.provider_dataset,
                        "source_release_id": obs.source_release_id,
                        "source_published_at": obs.source_published_at,
                        "publication_precision": obs.publication_precision,
                        "edition": edition,
                        "reference_url": reg.source_url
                        if reg.source in {"mospi-release", "rbi"}
                        else "https://data.imf.org/datasets/WEO"
                        if reg.source == "imf"
                        else "https://fred.stlouisfed.org/docs/api/fred/alfred.html",
                    },
                )
                vintages[
                    (
                        key,
                        obs.source_release_id,
                        obs.availability_basis,
                        obs.available_at,
                        obs.attributes.get("latest_vintage_on_or_before_cutoff"),
                    )
                ] += 1
            tables["observations"].append(rec)
            if reg.source == "mospi-release" and reg.indicator.startswith("cpi_"):
                weight = extract_weight(rec, reg, obs)
                if weight:
                    tables["cpi_weights"].append(weight)
        for (key, release, basis, available, vintage), count in vintages.items():
            tables["release_vintages"].append(
                {
                    "release_key": key,
                    "series_id": reg.series_id,
                    "run_id": manifest.run_id,
                    "source_release_id": release,
                    "availability_basis": basis,
                    "available_at": available,
                    "latest_provider_vintage": vintage,
                    "records": count,
                }
            )
    tables["provider_releases"].extend(release_rows.values())
    tables["series_registry"].extend(versions.values())
    for gap in inputs.gaps:
        if gap["reason"] in ("excluded", "outside_selection"):
            tables["quality_events"].append(
                {
                    "series_id": gap["series_id"],
                    "observation_id": None,
                    "period_start": None,
                    "severity": "warning",
                    "code": "catalogue_only",
                    "detail": gap["detail"],
                }
            )
    return versions
