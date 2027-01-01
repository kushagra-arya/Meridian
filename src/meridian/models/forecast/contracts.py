"""Durable exchange types for deterministic monthly forecast studies and immutable issues."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from meridian.ingest.contracts import Digest, check, shift_month

Method = Literal["persistence", "seasonal_naive", "mean", "ets", "elastic_net", "lightgbm"]
Horizon = Literal[1, 3, 6]
Split = Literal["validation", "calibration", "test"]
TARGETS = ("usa_cpi", "ind_cpi", "usa_ip", "usa_unemployment")


class Disabled(ValueError):
    """No approved series, unsupported horizon or current information set."""


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Registry(Record):
    name: str
    country: str
    method: str
    series_id: str
    source: str
    provider_code: str
    attribution: str
    frequency: Literal["M"] = "M"
    transform: Literal["YoY", "level"]
    unit: str
    native_unit: str
    base: str | None
    adjustment: str
    break_month: date | None
    definition_id: Digest
    supplement_hash: Digest | None
    snapshot_id: Digest
    fingerprint: Digest
    review_day: date
    start: date
    end: date
    usable: int
    missing: tuple[date, ...]
    availability: str
    vintage: Literal["READY_PSEUDO_REALTIME"] = "READY_PSEUDO_REALTIME"
    train_min: int
    holdout_min: int
    recent: int
    freshness: str
    retraining: str = "Expanding window. Refit on a new approved target history or specification."
    warnings: tuple[str, ...]


class Band(Record):
    level: Literal[80, 95]
    n: int
    rank: int
    radius: float | None = Field(ge=0)
    warning: str

    def bounds(self, point, *, rate):
        if self.radius is None:
            return None
        low, high = point - self.radius, point + self.radius
        return (max(0.0, low), min(100.0, high)) if rate else (max(-100.0, low), high)


class Model(Record):
    method: Method
    params: dict
    terms: tuple[str, ...] = ()
    centers: tuple[float, ...] = ()
    scales: tuple[float, ...] = ()
    coefficients: tuple[float, ...] = ()
    intercept: float = 0
    tree: str | None = None

    @model_validator(mode="after")
    def validate_fit(self):
        check((self.method == "lightgbm") == bool(self.tree))
        if self.method == "elastic_net":
            check(
                len(self.terms) == len(self.centers) == len(self.scales) == len(self.coefficients) > 0
            )
            check(min(self.scales) > 0)
        return self


class Fold(Record):
    series_type: Literal["meridian_backtest"] = "meridian_backtest"
    realization_type: Literal["official_latest_revised"] = "official_latest_revised"
    split: Split
    origin: date
    last_known: date
    target: date
    horizon: Horizon
    known_n: int
    training_pairs: int
    last_training_label: date
    actual: float
    predictions: dict[Method, float]

    @model_validator(mode="after")
    def chronology(self):
        o = self.origin.replace(day=1)
        check(self.last_known == shift_month(o, -1) and self.target == shift_month(o, self.horizon))
        check(self.last_training_label <= self.last_known < self.origin < self.target)
        check(self.training_pairs <= self.known_n and "persistence" in self.predictions)
        return self


class Metric(Record):
    n: int
    mae: float
    rmse: float
    bias: float
    skill: float | None
    direction_n: int
    direction: float | None


class Coverage(Record):
    issued: int
    coverage: float | None
    mean_width: float | None


class Study(Record):
    schema_version: Literal[1] = 1
    study_id: Digest
    version: str
    spec_hash: Digest
    implementation_hash: Digest
    seed: int
    libraries: dict[str, str]
    registry: Registry
    horizon: Horizon
    terms: tuple[str, ...]
    parameters: dict
    selection: dict[Method, Metric]
    champion: Method
    calibration: tuple[Band, Band]
    diagnostics: dict[str, float | None]
    results: dict[Method, Metric]
    coverage: tuple[Coverage, Coverage]
    subperiods: dict[str, dict[Method, Metric]]
    rows: tuple[Fold, ...]
    created_at: datetime

    @model_validator(mode="after")
    def check_dates(self):
        check(self.created_at.utcoffset() is not None)
        check(self.champion in self.results and self.champion in self.selection)
        check([f.origin for f in self.rows] == sorted({f.origin for f in self.rows}))
        check(
            all(
                f.horizon == self.horizon and set(f.predictions) == set(self.selection)
                for f in self.rows
            )
        )
        val, cal, test = (
            [f for f in self.rows if f.split == s] for s in ("validation", "calibration", "test")
        )
        check(val and cal and len(test) >= self.registry.holdout_min)
        check(val[-1].target <= cal[0].last_known and cal[-1].target <= test[0].last_known)
        check(all(f.known_n >= self.registry.train_min for f in test))
        check(all(x.n == len(cal) for x in self.calibration))
        narrow, wide = self.calibration
        check((narrow.level, wide.level) == (80, 95))
        check(wide.radius is None or (narrow.radius is not None and wide.radius >= narrow.radius))
        return self


class Artifact(Record):
    artifact_id: Digest
    study_id: Digest
    snapshot_id: Digest
    name: str
    version: str
    horizon: Horizon
    training_start: date
    training_end: date
    train_count: int
    training_pairs: int
    fitted: Model
    created_at: datetime

    @model_validator(mode="after")
    def valid(self):
        check(self.training_start <= self.training_end and 0 < self.training_pairs <= self.train_count)
        check(self.created_at.utcoffset() is not None)
        return self


class Prediction(Record):
    series_type: Literal["meridian_forecast"] = "meridian_forecast"
    forecast_id: Digest
    study_id: Digest
    artifact_id: Digest
    snapshot_id: Digest
    model_version: str
    champion: Method
    series_id: str
    name: str
    country: str
    source: str
    frequency: Literal["M"] = "M"
    unit: str
    transform: str
    cutoff: date
    target: date
    horizon: Horizon
    training_start: date
    training_end: date
    observed_n: int
    point: float
    persistence: float
    range80: tuple[float, float] | None
    range95: tuple[float, float] | None
    calibration_n: int
    freshness: str
    timestamp: datetime
    warnings: tuple[str, ...]
    assumptions: str = "Latest revised history, prior-month cap, no future exogenous inputs."

    @model_validator(mode="after")
    def validate_issue(self):
        check(self.timestamp.utcoffset() is not None)
        check(self.training_start <= self.training_end < self.cutoff < self.target)
        check(self.target == shift_month(self.cutoff, self.horizon))
        check(self.training_end == shift_month(self.cutoff, -1))
        check(0 <= self.point <= 100 if self.transform == "level" else self.point >= -100)
        a, b = self.range80, self.range95
        check(a is None or a[0] <= self.point <= a[1])
        check(b is None or (a is not None and b[0] <= a[0] <= a[1] <= b[1]))
        return self


class Sequence(Record):
    name: str
    cutoff: date
    forecasts: tuple[Prediction, ...]
    withheld: dict[str, str]
