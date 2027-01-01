"""Public immutable economic results. Native values and changes retain Decimal precision."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Definition:
    series_id: str
    country_iso3: str
    source: str
    provider_series_id: str
    provider_dataset: str
    indicator: str
    frequency: str
    canonical_unit: str
    unit_native: str
    measure_kind: str
    period_convention: str
    price_basis: str
    base_year: str | None
    seasonal_adjustment: str
    currency: str | None
    scale: int
    transformation: str
    transformation_version: str
    parent_series_id: str | None
    definition_id: str
    comparability_key: str
    attribution: str
    source_url: str
    permitted_use: str
    revision_eligibility: str
    stale_after_days: int | None
    supplement_hash: str | None = None


@dataclass(frozen=True, slots=True)
class Reading:
    period_start: date
    period_end: date
    period_label_native: str | None
    value: Decimal | None
    status: str
    record_class: str
    observation_id: str
    available_at: str | None
    availability_basis: str
    availability_precision: str
    source_release_id: str | None = None
    source_published_at: str | None = None
    publication_precision: str = "unknown"
    metadata_version: str | None = None
    raw_payload_id: str | None = None
    run_id: str | None = None
    parent_ids: tuple[str, ...] = ()
    quality_flags: tuple[str, ...] = ()
    is_partial: bool = False
    expected_days: int | None = None
    reported_days: int | None = None
    valid_days: int | None = None
    value_native: str | None = None
    latest_actual_label: str | None = None
    provider_update_note: str | None = None
    latest_vintage_on_or_before_cutoff: str | None = None

    @property
    def usable(self):
        return (
            self.value is not None
            and not self.is_partial
            and self.status not in {"missing", "projected"}
            and self.record_class not in {"projection", "staff_estimate", "forward_estimate", "missing"}
        )


@dataclass(frozen=True, slots=True)
class Context:
    definition: Definition
    snapshot_id: str
    as_of: str | None
    review_day: date
    latest_period: date | None
    latest_valid: Reading | None
    freshness: str
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Series:
    context: Context
    rows: tuple[Reading, ...]
    total: int
    offset: int = 0
    next_offset: int | None = None

    @property
    def definition(self):
        return self.context.definition


@dataclass(frozen=True, slots=True)
class Outlook:
    definition: Definition
    snapshot_id: str
    as_of: str | None
    edition: str | None
    latest_period: date | None
    rows: tuple[Reading, ...]
    warnings: tuple[str, ...]
