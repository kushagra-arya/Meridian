"""Single versioned interface for the offline registry and HTTP readers."""

from datetime import date, datetime
from math import sqrt
from statistics import fmean
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from meridian.ingest.contracts import Digest, check
from meridian.models.forecast.contracts import Prediction
from meridian.models.nowcast.contracts import Nowcast
from meridian.models.scenarios.contracts import Result as Scenario

State = Literal["unsupported", "missing", "stale", "partial", "ready", "error", "experimental"]
T = TypeVar("T")


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Envelope(Data, Generic[T]):  # noqa: UP046 - explicit TypeVar in generated OpenAPI models
    schema_version: Literal[1] = 1
    status: State
    snapshot_id: Digest | None
    data: T | None = None
    warnings: tuple[str, ...] = ()
    total: int | None = None
    next_offset: int | None = None


class EvaluationBand(Data):
    level: Literal[80, 95]
    lower: float
    upper: float
    n: int

    @model_validator(mode="after")
    def ordered(self):
        check(self.lower <= self.upper and self.n > 0)
        return self


class Origin(Data):
    kind: Literal["retrospective_backtest"] = "retrospective_backtest"
    cutoff: date
    target_period: date
    training_end: date
    n_train: int
    split: Literal["development", "calibration", "validation", "test"]
    prediction: float
    actual: float
    error: float
    reference: float | None = None
    published: date | None = None
    intervals: tuple[EvaluationBand, ...] = ()
    fit_id: Digest | None = None
    run_id: Digest | None = None

    @model_validator(mode="after")
    def valid(self):
        check(self.training_end < self.cutoff and self.training_end < self.target_period)
        check(self.published is None or self.published > self.cutoff)
        check(self.n_train > 0 and abs(self.error - (self.prediction - self.actual)) < 1e-9)
        if len(self.intervals) == 2:
            a, b = self.intervals
            check(a.level < b.level and b.lower <= a.lower <= a.upper <= b.upper)
        return self


class Metrics(Data):
    n: int
    mae: float
    rmse: float
    bias: float
    direction_n: int
    direction: float | None
    skill_vs_persistence: float | None
    intervals: dict[str, dict[str, float | int]]


def metrics(rows, baseline):
    check(rows, "empty evaluation")
    e = [r.error for r in rows]
    signs = []
    for r in rows:
        if r.reference is not None:
            p, y = r.prediction - r.reference, r.actual - r.reference
            if abs(p) > 1e-10 and abs(y) > 1e-10:
                signs.append(p * y > 0)
    coverage = {}
    for level in (80, 95):
        pairs = [(r.actual, b) for r in rows for b in r.intervals if b.level == level]
        if pairs:
            coverage[str(level)] = {
                "n": len(pairs),
                "coverage": fmean(b.lower <= y <= b.upper for y, b in pairs),
                "width": fmean(b.upper - b.lower for _, b in pairs),
            }
    mae = fmean(map(abs, e))
    return Metrics(
        n=len(rows),
        mae=mae,
        rmse=sqrt(fmean(v * v for v in e)),
        bias=fmean(e),
        direction_n=len(signs),
        direction=fmean(signs) if signs else None,
        skill_vs_persistence=1 - mae / baseline if baseline else None,
        intervals=coverage,
    )


class Window(Data):
    start: date
    end: date
    n: int


class Model(Data):
    schema_version: Literal[1] = 1
    feature_schema_version: Literal[1] = 1
    model_id: Digest
    task: Literal["monthly", "nowcast", "scenario"]
    country: str
    target: str
    family: str
    role: str
    version: str
    active: bool
    status: State
    inference_status: State
    snapshot_id: Digest
    evaluation_id: Digest
    definition: str
    basis: str
    unit: str
    horizon: int | None = None
    stage: int | None = None
    parameters: dict
    features: tuple[str, ...]
    dependencies: dict[str, str]
    dependency_basis: str
    implementation_hash: Digest
    feature_hash: Digest
    training_cutoff: date
    training_start: date
    training_end: date
    windows: dict[str, Window]
    scores: Metrics
    artifacts: dict[str, Digest]
    warnings: tuple[str, ...] = ()


class PredictionRecord(Data):
    model_id: Digest
    kind: Literal["retrospective_nowcast", "monthly_issue"]
    status: State
    snapshot_id: Digest
    cutoff: date
    recorded_at: datetime
    result: Nowcast | Prediction


class ScenarioState(Data):
    reference: Scenario
    quarters: tuple[date, ...]
    levels: tuple[tuple[float, float, float], ...]
    anchor: tuple[float, float]
    coefficients: tuple[tuple[float, float, float, float], ...] = Field(max_length=5000)
    noise: tuple[tuple[float, ...], ...] = Field(max_length=5000)
    short_noise: tuple[tuple[float, ...], ...] = Field(default=(), max_length=5000)
    configuration: dict


class Registry(Data):
    schema_version: Literal[1] = 1
    snapshot_id: Digest
    models: dict[Digest, Model]
    history: dict[Digest, tuple[Origin, ...]]
    predictions: tuple[PredictionRecord, ...]
    study_hashes: dict[str, Digest]
    scenario: ScenarioState | None = None

    @model_validator(mode="after")
    def links(self):
        check(self.models.keys() == self.history.keys())
        for key, m in self.models.items():
            rows = self.history[key]
            check(key == m.model_id and m.snapshot_id == self.snapshot_id)
            check(len({(r.cutoff, r.target_period) for r in rows}) == len(rows))
            check(m.scores.n == sum(r.split == "test" for r in rows))
        for p in self.predictions:
            check(
                p.model_id in self.models and p.snapshot_id == p.result.snapshot_id == self.snapshot_id
            )
        return self


class Match(Data):
    left: Digest
    right: Digest
    left_metrics: Metrics
    right_metrics: Metrics
    start: date
    end: date
    omitted: tuple[int, int]
    periods: tuple[tuple[date, date], ...]


def compare(reg, left, right):
    a, b = reg.models[left], reg.models[right]
    criteria = (
        "country",
        "target",
        "task",
        "unit",
        "basis",
        "definition",
        "horizon",
        "stage",
        "snapshot_id",
    )
    check(all(getattr(a, k) == getattr(b, k) for k in criteria), "incompatible evaluation definitions")
    x, y = (
        {(r.cutoff, r.target_period): r for r in reg.history[k] if r.split == "test"}
        for k in (left, right)
    )
    common = sorted(x.keys() & y.keys())
    check(
        common
        and all(
            (x[t].actual, x[t].published, x[t].reference)
            == (y[t].actual, y[t].published, y[t].reference)
            for t in common
        ),
        "unmatched outcomes",
    )
    scores = [metrics([data[t] for t in common], None) for data in (x, y)]
    return Match(
        left=left,
        right=right,
        left_metrics=scores[0],
        right_metrics=scores[1],
        start=common[0][0],
        end=common[-1][0],
        omitted=(len(x) - len(common), len(y) - len(common)),
        periods=common,
    )
