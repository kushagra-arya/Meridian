"""Typed, JSON-only nowcast contracts. All information dates are inclusive days."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from meridian.ingest.contracts import Digest, check

Model = Literal["persistence", "average", "lag_ridge", "ridge", "pca_ridge", "qtd_ridge"]
MODELS = ("persistence", "average", "lag_ridge", "ridge", "pca_ridge", "qtd_ridge")


class Unavailable(ValueError):
    """An unsupported economy, origin, evidence set or model. No estimate is returned."""


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Evidence(Record):
    code: Literal["GDPC1", "PAYEMS"]
    series_id: str
    information_day: date
    provider_vintage: date | None
    units: str
    base: str | None
    adjustment: str
    raw_payloads: tuple[Digest, ...]


class Signal(Record):
    gdp_period: date
    gdp_yoy: float | None
    payroll_period: date
    payroll_yoy: float | None
    qtd_months: tuple[date, ...]
    qtd_mean_payroll_yoy: float | None
    # Exact calendar mask, including months for which a release is still unavailable.
    payroll_mask: tuple[bool, bool, bool]


class Example(Record):
    quarter: date
    features: Signal
    target: float


class Design(Record):
    quarter: date
    cutoff: date
    stage: Literal[1, 2, 3]
    training_cutoff: date
    features: Signal
    training: tuple[Example, ...]
    inputs: tuple[Evidence, Evidence]
    train_inputs: tuple[Evidence, Evidence]
    snapshot_id: Digest
    archive_hash: Digest
    warnings: tuple[str, ...]

    @model_validator(mode="after")
    def aligned(self):
        check(self.quarter <= self.cutoff and self.training_cutoff <= self.cutoff, "future panel")
        check(all(p.information_day == self.cutoff for p in self.inputs), "feature cutoff differs")
        check(
            all(p.information_day == self.training_cutoff for p in self.train_inputs),
            "training cutoff differs",
        )
        starts = [e.quarter for e in self.training]
        check(
            starts == sorted(set(starts)) and all(q < self.quarter for q in starts),
            "future or duplicate target",
        )
        return self


class Outcome(Record):
    quarter: date
    publication: date
    value: float
    units: str
    source: str
    release_payload: Digest
    prior_day_payload: Digest


class Fit(Record):
    method: Model
    names: tuple[str, ...]
    centers: tuple[float, ...]
    scales: tuple[float, ...]
    weights: tuple[float, ...]
    intercept: float
    penalty: float
    pc_loadings: tuple[float, ...] = ()
    explained_fraction: float | None = None

    @model_validator(mode="after")
    def shape(self):
        check(len(self.names) == len(self.centers) == len(self.scales) == len(self.weights))
        check(all(v > 0 for v in self.scales) and self.penalty >= 0)
        check((self.method == "pca_ridge") == bool(self.pc_loadings))
        return self


class Artifact(Record):
    schema_version: Literal[1] = 1
    model_version: str
    implementation_hash: Digest
    configuration_hash: Digest
    snapshot_id: Digest
    archive_hash: Digest
    training_hash: Digest
    training_inputs: tuple[Evidence, Evidence]
    training_cutoff: date
    stage: Literal[1, 2, 3]
    first_quarter: date
    last_quarter: date
    observations: int = Field(ge=60)
    fit: Fit


class Influence(Record):
    name: str
    value: float
    standardized_value: float
    coefficient: float
    contribution_pp: float


class Score(Record):
    n: int
    mae: float
    rmse: float
    bias: float
    direction_n: int
    direction_accuracy: float | None
    mae_skill_persistence: float | None
    mae_skill_average: float | None


class Band(Record):
    nominal: Literal[80, 95]
    calibration_n: int
    lower: float | None
    upper: float | None
    diagnostic: str


class Nowcast(Record):
    schema_version: Literal[1] = 1
    run_id: Digest
    recorded_at: datetime
    economy: Literal["USA"] = "USA"
    target: Literal["GDPC1 first-release real GDP YoY, percent"] = (
        "GDPC1 first-release real GDP YoY, percent"
    )
    quarter: date
    cutoff: date
    stage: Literal[1, 2, 3]
    model_version: str
    snapshot_id: Digest
    artifact_id: Digest
    training_cutoff: date
    training_start: date
    training_end: date
    training_n: int
    features: Signal
    sources: tuple[Evidence, Evidence]
    point: float
    intercept: float
    influences: tuple[Influence, ...]
    intervals: tuple[Band, Band]
    # Only earlier test outcomes already released by this information day.
    evaluated_metrics: Score | None
    calibration_quarters: tuple[date, ...]
    warnings: tuple[str, ...]

    @model_validator(mode="after")
    def integrity(self):
        check(self.recorded_at.utcoffset() is not None)
        check(self.training_end < self.quarter <= self.cutoff and self.training_cutoff <= self.cutoff)
        check(all(e.information_day == self.cutoff for e in self.sources))
        check(abs(self.intercept + sum(x.contribution_pp for x in self.influences) - self.point) < 1e-9)
        narrow, wide = self.intervals
        check((narrow.nominal, wide.nominal) == (80, 95))
        for b in self.intervals:
            check(b.calibration_n == len(self.calibration_quarters))
            check((b.lower is None) == (b.upper is None))
            check(b.lower is None or b.lower <= self.point <= b.upper)
        check(
            wide.lower is None
            or (narrow.lower is not None and wide.lower <= narrow.lower <= narrow.upper <= wide.upper)
        )
        return self


class Evaluation(Record):
    actual: Outcome
    cutoff: date
    stage: Literal[1, 2, 3]
    split: Literal["development", "holdout"]
    training_n: int
    estimates: dict[Model, float]
    run_id: Digest
    intervals: tuple[Band, Band]

    @model_validator(mode="after")
    def valid(self):
        check(set(self.estimates) == set(MODELS) and self.actual.publication > self.cutoff)
        return self
