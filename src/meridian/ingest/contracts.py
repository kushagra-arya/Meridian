"""Version 1 exchange types. Treat values, time precision and missing tokens as data."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from meridian.http import redact

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=2048)]
Source = Literal["fred", "alfred", "wdi", "imf", "mospi", "mospi-release", "oecd", "rbi"]


def now() -> datetime:
    return datetime.now(UTC)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def identity(*parts) -> str:
    return digest(json.dumps(parts, default=str, separators=(",", ":"), sort_keys=True).encode())


def check(ok, message="unexpected provider schema"):
    if not ok:
        raise ValueError(message)


def shift_month(start: date, n: int) -> date:
    index = start.month - 1 + n
    return date(start.year + index // 12, index % 12 + 1, 1)


def period(start: date, freq: str) -> tuple[date, date]:
    if freq == "W":
        return start - timedelta(days=6), start
    # WSS fortnightly credit and M3 are point-in-time snapshots.
    if freq in ("D", "fortnightly"):
        return start, start
    check(start.day == 1)
    if freq == "Q":
        check(start.month in (1, 4, 7, 10))
    return start, shift_month(start, {"M": 1, "Q": 3, "A": 12}[freq]) - timedelta(days=1)


def precision(label: str | None) -> str:
    if not label:
        return "unknown"
    if len(label) == 10:
        date.fromisoformat(label)
        return "date"
    check(datetime.fromisoformat(label).utcoffset() is not None)
    return "timestamp"


def safe_url(value: str) -> str:
    parsed = urlsplit(value)
    check(
        parsed.scheme == "https"
        and parsed.hostname
        and parsed.username is None
        and redact(value) == value,
        "unsafe request reference",
    )
    return value


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    schema_version: Literal[1] = 1

    @model_validator(mode="before")
    @classmethod
    def require_wire_version(cls, value, info: ValidationInfo):
        if info.mode == "json":
            check(
                isinstance(value, dict) and value.get("schema_version") == 1,
                "unsupported or missing wire version",
            )
        return value

    @field_validator("*")
    @classmethod
    def utc_only(cls, value):
        if isinstance(value, datetime):
            check(value.utcoffset() == timedelta(0), "UTC required")
        return value


class Registry(Contract):
    series_id: Text
    source: Source
    provider: Text
    provider_dataset: Text
    provider_series_id: Text
    country_iso3: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    indicator: Text
    frequency: Literal["A", "Q", "M", "W", "D", "fortnightly", "basket"]
    unit_native: Text
    scale: int | None
    canonical_unit: Text
    seasonal_adjustment: Text
    price_basis: Text
    currency: Literal["INR", "USD"] | None
    base_year: str | None
    period_convention: Text
    transformation: Text
    release_metadata: str | None
    source_url: Text
    attribution: Text
    permitted_use: Text
    metadata_version: Digest
    _url = field_validator("source_url")(safe_url)


class Query(Contract):
    source: Source
    country: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    series: Text
    start: date
    end: date
    limit: int = Field(default=10, ge=1, le=500)
    as_of: date | None = None

    @model_validator(mode="after")
    def bounds(self):
        check(date(1900, 1, 1) <= self.start <= self.end <= date(2100, 12, 31), "invalid range")
        check((self.source == "alfred") == bool(self.as_of), "as-of required only for ALFRED")
        if self.as_of:
            check(self.end <= self.as_of <= now().date(), "invalid as-of")
        return self


class Observation(Contract):
    series_id: Text
    period_start: date
    period_end: date
    period_label_native: Text
    frequency: Text
    value_native: str | None
    unit_native: Text
    status: Literal["published", "provisional", "estimate", "projected", "missing", "unknown"]
    status_native: str | None = None
    source_release_id: str | None = None
    source_published_at: str | None = None
    publication_precision: Literal["date", "timestamp", "unknown"]
    retrieved_at: datetime
    first_seen_at: datetime
    available_at: str | None
    availability_basis: Literal[
        "verified_historical_vintage", "documented_release", "local_first_seen", "unknown"
    ]
    availability_precision: Literal["date", "timestamp", "unknown"]
    raw_payload_id: Digest
    quality_flags: tuple[str, ...] = ()
    metadata_version: Digest
    attributes: dict[str, str | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def semantics(self):
        check(self.period_start <= self.period_end and self.first_seen_at <= self.retrieved_at)
        anchor = self.period_end if self.frequency == "W" else self.period_start
        check(period(anchor, self.frequency) == (self.period_start, self.period_end))
        check(precision(self.source_published_at) == self.publication_precision)
        check(precision(self.available_at) == self.availability_precision)
        if self.availability_basis == "local_first_seen":
            check(self.available_at and datetime.fromisoformat(self.available_at) == self.first_seen_at)
        elif self.availability_basis == "verified_historical_vintage":
            check(self.available_at == self.source_release_id and self.availability_precision == "date")
        elif self.availability_basis == "documented_release":
            check(self.available_at and self.available_at == self.source_published_at)
        else:
            check(self.available_at is None)
        if self.status == "missing":
            check(self.value_native in (None, "", ".", "..", "NA", "N/A", "-", "..."))
        else:
            try:
                check(
                    self.value_native
                    and re.fullmatch(
                        r"[+-]?(?:\d+(?:\.\d+)?|\d{1,3}(?:,\d{2})*,\d{3})(?:[eE][+-]?\d+)?",
                        self.value_native,
                    )
                )
                check(Decimal(self.value_native.replace(",", "")).is_finite())
            except InvalidOperation as exc:
                raise ValueError("invalid number") from exc
        return self

    @property
    def slot(self):
        return self.series_id, self.period_start, self.period_end, self.source_release_id

    @property
    def version(self):
        return identity(
            self.slot,
            self.value_native,
            self.status,
            self.status_native,
            self.unit_native,
            self.metadata_version,
        )


class Retrieval(Contract):
    source: Source
    request_ref: Text
    status: int | None = Field(default=None, ge=100, le=599)
    retrieved_at: datetime
    size_bytes: int = Field(ge=0)
    raw_payload_id: Digest | None
    media: str | None = None
    role: Text
    attempt: int = Field(ge=1)
    stored: bool = False
    outcome: Text
    _url = field_validator("request_ref")(safe_url)


class Failure(Contract):
    code: Text
    message: Text
    http_status: int | None = None


class Manifest(Contract):
    run_id: Annotated[str, Field(pattern="^[0-9a-f]{32}$")]
    query: Query
    series_id: Text
    started_at: datetime
    completed_at: datetime
    state: Literal["success", "empty", "failed"]
    records: int = Field(ge=0)
    duplicates: int = Field(ge=0)
    revisions: int = Field(ge=0)
    repeats: int = Field(ge=0)
    truncated: bool
    retrievals: tuple[Retrieval, ...]
    checksums: dict[str, Digest]
    error: Failure | None = None

    @model_validator(mode="after")
    def consistent(self):
        check(self.completed_at >= self.started_at)
        check((self.state == "failed") == bool(self.error))
        check((self.state == "success") == (self.records > 0))
        check(all(r.source == self.query.source for r in self.retrievals))
        return self
