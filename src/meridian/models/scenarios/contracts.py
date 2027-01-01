"""Versioned data-only contracts for local conditional GDP experiments."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from meridian.ingest.contracts import Digest, check, shift_month


class Unavailable(ValueError):
    """Insufficient observations, authorization in the catalogue or statistical support."""


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Spec(Record):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")
    economy: Literal["USA", "IND"] = "USA"
    horizon: int = Field(strict=True, ge=1, le=4)
    variable: Literal["funds", "payroll"]
    unit: Literal["pp", "bp"]
    kind: Literal["impulse", "sustained", "path"]
    implementation: date
    values: tuple[float, ...] = Field(min_length=1, max_length=4)

    @field_validator("values", mode="before")
    @classmethod
    def numeric(cls, x):
        check(
            isinstance(x, (list, tuple)) and len(x) <= 4 and all(type(v) in (int, float) for v in x),
            "expected up to four numeric deviations",
        )
        return x

    @model_validator(mode="after")
    def valid(self):
        check(self.variable == "funds" or self.unit == "pp", "Payroll growth shocks use pp")
        check(self.kind == "path" or len(self.values) == 1, "one size required")
        return self

    @property
    def pp(self):
        return tuple(x / (100 if self.unit == "bp" else 1) for x in self.values)


class Source(Record):
    series_id: str
    code: str
    frequency: str
    unit: str
    adjustment: str
    base: str | None
    attribution: str
    start: date
    end: date
    observed: int
    missing: int
    definition_id: str
    availability_basis: str


class Limit(Record):
    low_pp: float
    high_pp: float
    observed_min: float
    observed_max: float
    typical_low: float
    typical_high: float
    step_min: float
    step_max: float


class Estimate(Record):
    exposure_lag: int
    first_target: date
    last_target: date
    n: int
    intercept: float
    gdp: float
    payroll: float
    funds: float
    penalty: float
    vif: dict[str, float]
    residual_acf1: float
    residual_sd: float

    @property
    def coefficients(self):
        return (self.intercept, self.gdp, self.payroll, self.funds)


class Range(Record):
    point: float
    lower80: float
    upper80: float
    lower95: float
    upper95: float

    @model_validator(mode="after")
    def valid(self):
        check(
            self.lower95 <= self.lower80 <= self.upper80 <= self.upper95, "non-nested simulation ranges"
        )
        return self


class Step(Record):
    horizon: int
    quarter: date
    exposure_month: date
    baseline_funds_pct: float
    scenario_funds_pct: float
    baseline_payroll_yoy: float
    scenario_payroll_yoy: float
    baseline: Range
    scenario: Range
    delta_pp: Range

    @model_validator(mode="after")
    def valid(self):
        check(abs(self.scenario.point - self.baseline.point - self.delta_pp.point) < 1e-10)
        return self


class Score(Record):
    horizon: int
    n: int
    mae: float
    rmse: float
    bias: float
    persistence_mae: float
    persistence_rmse: float
    skill: float | None
    coverage80: float
    width80: float
    coverage95: float
    width95: float


class Result(Record):
    schema_version: Literal[1] = 1
    record_type: Literal["conditional_research_scenario"] = "conditional_research_scenario"
    run_id: Digest
    spec_id: Digest
    model_version: str
    model_id: Digest
    snapshot_id: Digest
    cutoff: date
    recorded_at: datetime
    target: str = "US quarterly real GDP YoY percent, calendar quarters"
    sources: tuple[Source, ...]
    estimate: Estimate
    limits: dict[str, Limit]
    bootstrap: dict
    validation_start: date
    validation_end: date
    anchor_month: date
    bridge_quarter: date
    bridge: Range
    evaluation: tuple[Score, ...]
    steps: tuple[Step, ...]
    assumptions: tuple[str, ...]
    warnings: tuple[str, ...]

    @model_validator(mode="after")
    def valid(self):
        check(self.recorded_at.utcoffset() is not None and self.anchor_month < self.cutoff)
        check(1 <= len(self.steps) <= 4 and all(v.quarter > self.cutoff for v in self.steps))
        check(
            all(
                s.horizon == j
                and s.quarter == shift_month(self.bridge_quarter, 3 * j)
                and s.exposure_month == shift_month(s.quarter, -1)
                for j, s in enumerate(self.steps, 1)
            )
        )
        return self
