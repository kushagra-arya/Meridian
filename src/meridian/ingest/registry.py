"""Resolve requests only against verified audit mappings and the narrower ingestion allowlist."""

import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from meridian.audit import RECEIPTS
from meridian.catalogue import checked

from .contracts import Query, Registry, Source, check, identity, shift_month


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    host: str
    mode: Literal["api", "manual", "release"] = "api"
    timeout: int = Field(18, ge=1, le=60)
    interval: float = Field(1, ge=0.5, le=120)
    retries: int = Field(2, ge=0, le=3)
    max_bytes: int = Field(512_000, ge=1024, le=2_000_000)
    max_pages: int = Field(12, ge=1, le=20)
    max_years: int = Field(5, ge=1, le=10)
    retain_raw: bool
    codes: set[str]


class WEO(BaseModel):
    flow: str
    horizon: PositiveInt
    projection_years: dict[str, dict[str, list[int]]]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    providers: dict[Source, Policy]
    countries: set[str]
    disabled: dict[str, str]
    weo: WEO
    smoke: list[list[str]]


SOURCE = {
    "FRED": "fred",
    "ALFRED": "alfred",
    "World Bank": "wdi",
    "IMF": "imf",
    "MoSPI": "mospi",
    "RBI": "rbi",
    "OECD": "oecd",
}


def registered(row, source, evidence):
    code = row["provider_series_id_or_query"]
    country = row["country_iso3"]
    indicator = row["canonical_indicator_id"]
    unit = row["source_unit"]
    url = row["source_url"]
    attribution = row["provider"] + " / " + row["provider_dataset"]
    if source in ("fred", "alfred"):
        meta = evidence["fred_meta:" + code]["metadata"]
        unit = meta["units"]
        check(
            (meta["frequency_short"], meta["seasonal_adjustment_short"])
            == (row["frequency"], row["seasonal_adjustment"])
        )
    elif source == "wdi":
        attribution += " / " + evidence["wb_" + code]["title"]
    currency = "INR" if "INR" in unit else "USD" if "USD" in unit or "Dollar" in unit else None
    scale = next(
        (
            n
            for s, n in [("billion", 9), ("million", 6), ("crore", 7), ("thousand", 3)]
            if s in unit.lower()
        ),
        0,
    )
    values = {
        "series_id": f"{source}.{country}.{indicator}",
        "source": source,
        "provider": row["provider"],
        "provider_dataset": row["provider_dataset"],
        "provider_series_id": code,
        "country_iso3": country,
        "indicator": indicator,
        "frequency": row["frequency"],
        "unit_native": unit,
        "scale": scale,
        "canonical_unit": row["canonical_unit"],
        "seasonal_adjustment": row["seasonal_adjustment"],
        "price_basis": row["price_basis"],
        "currency": currency,
        "base_year": row["base_year"],
        "period_convention": row["country_or_calendar_convention"],
        "transformation": row["transformation"],
        "release_metadata": row["verified_release_metadata"],
        "source_url": url,
        "attribution": attribution,
        "permitted_use": row["license_or_usage_notes"],
    }
    return Registry(**values, metadata_version=identity(values))


def revised(registry, **changes):
    values = registry.model_dump(exclude={"metadata_version", "schema_version"})
    values.update(changes)
    return Registry(**values, metadata_version=identity(values))


class Catalogue:
    def __init__(self):
        self.settings = Settings.model_validate(
            yaml.safe_load(Path("config/ingestion.yaml").read_text(encoding="utf8"))
        )
        self.evidence = {r["id"]: r for r in json.loads(RECEIPTS.read_text(encoding="utf8"))}
        self.rows = checked()
        self.mappings = {}
        self.entries = {}
        self.lookup = {}
        for row in self.rows:
            source = SOURCE.get(row["provider"])
            if source == "mospi" and row["receipt_id"] in {"india_gdp", "india_nov", "india_iip"}:
                source = "mospi-release"
            if row["status"] != "verified" or source not in self.settings.providers:
                continue
            code = row["provider_series_id_or_query"]
            indicator = row["canonical_indicator_id"]
            alias = code if source in {"fred", "alfred", "wdi"} else indicator
            if source == "imf":
                alias = code.split(".")[1]
            if alias not in self.settings.providers[source].codes:
                continue
            country = row["country_iso3"]
            if country not in self.settings.countries:
                continue
            reg = registered(row, source, self.evidence)
            check(reg.series_id not in self.entries, "duplicate stable series id")
            self.entries[reg.series_id] = reg
            self.mappings[reg.series_id] = row
            for key in {alias, indicator, code, reg.series_id}:
                lookup = source, country, key
                check(lookup not in self.lookup, "ambiguous series alias")
                self.lookup[lookup] = reg

    def resolve(self, query: Query) -> Registry:
        reg = self.lookup.get((query.source, query.country, query.series))
        check(reg is not None, "unapproved series or country")
        policy = self.settings.providers[query.source]
        check((query.end - query.start).days < policy.max_years * 366, "range too large")
        if query.source == "mospi" and not getattr(self, "historical", False):
            check(query.end < shift_month(query.start.replace(day=1), 3), "maximum three months")
        if query.source == "imf":
            check(
                self.settings.weo.horizon - query.start.year < policy.max_years
                and query.end.year <= self.settings.weo.horizon,
                "outside WEO tail",
            )
        return reg
