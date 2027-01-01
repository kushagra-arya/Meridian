"""Optional snapshot-bound coverage archives. Keep exact cuts and separate bases."""

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from meridian.backfill.archive import read
from meridian.ingest.contracts import check, digest, identity, period, shift_month
from meridian.pit.access import instant
from meridian.pit.extension import FREQUENCIES, read_us_panel
from meridian.pit.extension import ROOT as US_ROOT
from meridian.pit.india_extension import IDS, ROOT, read_india
from meridian.warehouse.derive import ratio

from .types import Definition, Reading

DECISION = Path("reports/07_data_coverage_decision.json")
VERSION = "analytics.1"
SPECS = {
    "cpi": ("cpi_headline", "All India Combined general CPI", "consumer basket", "2024"),
    "iip": ("iip_overall", "All India total IIP", "n/a", "2022-23"),
    "gdp": ("real_gdp", "Quarterly real GDP", "constant", "2022-23"),
}


def growth(rows, method, frequency):
    lag = {"yoy": 12, "qoq": 3, "mom": 1}[method]
    check(method == "yoy" or (frequency, method) in {("Q", "qoq"), ("M", "mom")})
    index = {r.period_start: r for r in rows}
    for r in rows:
        prior = index.get(shift_month(r.period_start, -lag))
        if not prior or not prior.usable or not r.usable:
            continue
        value = ratio(r.value, prior.value)
        if value is None:
            continue
        parents = (prior.observation_id, r.observation_id)
        flags = tuple(sorted(set(prior.quality_flags + r.quality_flags)))
        check(
            prior.source_release_id == r.source_release_id
            and prior.availability_basis == r.availability_basis
        )
        at = (
            r.available_at
            if r.availability_precision == "date"
            else max(prior.available_at, r.available_at, key=instant)
        )
        yield Reading(
            r.period_start,
            r.period_end,
            r.period_label_native,
            value,
            "derived",
            "derived",
            identity(VERSION, method, parents),
            at,
            r.availability_basis,
            r.availability_precision,
            source_release_id=r.source_release_id,
            parent_ids=parents,
            quality_flags=flags,
            metadata_version=VERSION,
        )


def india_supplement(snapshot_id):
    path = ROOT / "selected.json"
    if not DECISION.exists() or not path.is_file():
        return
    decision = read(DECISION)
    if decision["snapshot_id"] != snapshot_id:
        return
    checksum = digest(path.read_bytes())
    check(checksum == decision["input_manifests"][path.as_posix()], "MoSPI supplement digest mismatch")
    for kind, sid in IDS.items():
        data = read_india(kind)
        indicator, title, prices, base = SPECS[kind]
        freq = "Q" if kind == "gdp" else "M"
        unit = data[0]["unit"]
        definition = Definition(
            series_id=sid,
            country_iso3="IND",
            source="mospi",
            provider_series_id=title,
            provider_dataset="MoSPI " + ("NAS" if kind == "gdp" else kind.upper()),
            indicator=indicator,
            frequency=freq,
            canonical_unit=unit,
            unit_native=unit,
            measure_kind="level" if kind == "gdp" else "index",
            period_convention="FY Apr-Mar, Q1 ends Jun, Q2 Sep" if kind == "gdp" else "India calendar",
            price_basis=prices,
            base_year=base,
            seasonal_adjustment="unknown",
            currency="INR" if kind == "gdp" else None,
            scale=7 if kind == "gdp" else 0,
            transformation="native_value_in_reported_scale",
            transformation_version=VERSION,
            parent_series_id=None,
            definition_id=identity(sid, base, VERSION),
            comparability_key=identity(sid, base),
            attribution="MoSPI / NSO, " + title,
            source_url=data[0]["request_url"].split("?")[0],
            permitted_use="Local research. Review provider terms before redistribution.",
            revision_eligibility="local_first_seen",
            stale_after_days=130 if freq == "Q" else 65,
            supplement_hash=checksum,
        )
        rows = []
        for r in data:
            check(r["unit"] == unit and r["base_year"] == base and r["series_id"] == sid)
            start, end = period(date.fromisoformat(r["period_start"]), freq)
            rows.append(
                Reading(
                    start,
                    end,
                    r["period_label_native"],
                    Decimal(r["value_native"]),
                    r["status"],
                    "provider_latest",
                    identity(sid, start, r["raw_payload_id"]),
                    r["observed_at"],
                    "local_first_seen",
                    "timestamp",
                    metadata_version=r["version"],
                    raw_payload_id=r["raw_payload_id"],
                    value_native=r["value_native"],
                    quality_flags=("official_back_series",) if r["version"] == "Back" else (),
                )
            )
        yield definition, rows
        for method in ("yoy", "qoq" if freq == "Q" else "mom"):
            yield (
                replace(
                    definition,
                    series_id=sid + "." + method,
                    indicator=indicator + "." + method,
                    canonical_unit="%",
                    scale=0,
                    currency=None,
                    measure_kind="percent_change",
                    transformation=method,
                    parent_series_id=sid,
                    definition_id=identity(sid, method, VERSION),
                    comparability_key=identity(sid, method),
                ),
                list(growth(rows, method, freq)),
            )


def us_panel(snapshot_id, parent, code, cutoff, transformation):
    """Use the metadata in force at this exact sampled ALFRED cutoff."""
    path = US_ROOT / "evaluation.json"
    check(DECISION.is_file() and path.is_file(), "US vintage supplement absent")
    decision = read(DECISION)
    checksum = digest(path.read_bytes())
    check(
        snapshot_id == decision["snapshot_id"]
        and checksum == decision["input_manifests"][path.as_posix()],
        "US vintage supplement mismatch",
    )
    panel = read_us_panel(code, cutoff)
    unit = panel["metadata"]["units"]
    base = re.search(r"\d{4}", unit)
    payload = panel["receipt"]["sha256_read"]
    sid = "alfred-panel.USA." + parent.indicator
    definition = replace(
        parent,
        source="alfred",
        series_id=sid,
        unit_native=unit,
        canonical_unit=unit,
        base_year=base.group() if base else None,
        revision_eligibility="exact_sampled_vintage",
        source_url="https://api.stlouisfed.org/fred/series/observations",
        attribution="ALFRED / " + parent.provider_dataset,
        stale_after_days=None,
        transformation_version=VERSION,
        definition_id=identity(sid, unit, VERSION),
        comparability_key=identity(sid, unit),
        supplement_hash=checksum,
    )
    freq = FREQUENCIES[code]
    check(parent.frequency == freq and parent.provider_series_id == code)
    rows = []
    for t, value in sorted(panel["values"].items()):
        status = "published" if value is not None else "missing"
        rows.append(
            Reading(
                t,
                period(t, freq)[1],
                str(t),
                value,
                status,
                status,
                identity(sid, payload, cutoff, t),
                cutoff,
                "verified_historical_vintage",
                "date",
                source_release_id=cutoff,
                metadata_version=definition.definition_id,
                raw_payload_id=payload,
                value_native=str(value) if value is not None else None,
            )
        )
    if transformation == "native":
        return definition, rows
    check(transformation in {"yoy", "mom" if freq == "M" else "qoq"}, "invalid vintage transform")
    return replace(
        definition,
        series_id=sid + "." + transformation,
        parent_series_id=sid,
        canonical_unit="%",
        indicator=definition.indicator + "." + transformation,
        measure_kind="percent_change",
        transformation=transformation,
        currency=None,
        scale=0,
        seasonal_adjustment="SA level ratio, not annualized" if code == "GDPC1" else "SA",
        definition_id=identity(definition.definition_id, transformation),
        comparability_key=identity(definition.comparability_key, transformation),
    ), list(growth(rows, transformation, freq))
