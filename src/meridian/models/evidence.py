"""Shared snapshot-bound, calendar-exact YoY inputs for descriptive studies."""

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from meridian.analytics import Research
from meridian.analytics.reader import day
from meridian.backfill.archive import read
from meridian.ingest.contracts import check, identity, shift_month
from meridian.warehouse.derive import ratio


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Point(Record):
    period: date
    end: date
    value: float
    available_at: str
    observation_id: str


class Source(Record):
    series_id: str
    provider_code: str
    frequency: str
    attribution: str
    country: str
    base: str
    adjustment: str
    unit: str = "YoY percent"
    basis: str = "local_first_seen"
    definition_id: str
    supplement_hash: str | None
    latest: date
    missing: tuple[date, ...]
    freshness: str


class Input(Record):
    source: Source
    points: tuple[Point, ...]


class Provenance(Record):
    version: str
    configuration_id: str
    snapshot_id: str
    cutoff: date
    sources: tuple[Source, ...]


class Evidence:
    def __init__(self, as_of=None):
        self.cfg = yaml.safe_load(Path("config/structure.yaml").read_bytes())
        self.policy = yaml.safe_load(Path("config/point_in_time.yaml").read_bytes())["methods"]
        review = read(Path("reports/07_data_coverage_decision.json"))
        self.gates = {
            (r["country"], r["method"]): r
            for r in review["matrix"]
            if r["method"] in ("regimes", "break_gdp", "break_cpi")
        }
        self.db = Research(snapshot_id=review["snapshot_id"])
        self.cutoff = day(as_of) if as_of is not None else self.db.review_day
        check(self.cutoff <= self.db.review_day, "cutoff beyond reviewed inventory")
        self.cache = {}

    def provenance(self, *sources):
        return Provenance(
            version=self.cfg["version"],
            configuration_id=identity(self.cfg, self.policy),
            snapshot_id=self.db.snapshot_id,
            cutoff=self.cutoff,
            sources=sources,
        )

    def load(self, name):
        if name in self.cache:
            return self.cache[name]
        check(name in self.cfg["targets"], "unsupported input")
        spec = self.cfg["targets"][name]
        sid = spec["series"]
        iso = sid.split(".")[1]
        freq = spec["frequency"]
        gate = self.gates[iso, "break_gdp" if freq == "Q" else "break_cpi"]
        check(gate["series_id"] == sid and gate["status"] in ("CONDITIONAL", "READY_PSEUDO_REALTIME"))
        original = self.db.series(iso, sid, frequency=freq, as_of=self.cutoff)
        s = self.db.series(iso, sid, frequency=freq, transformation="yoy", as_of=self.cutoff)
        d = original.definition
        check(
            d.provider_series_id == spec["code"]
            and d.seasonal_adjustment == spec["adjustment"]
            and d.base_year == spec["base"]
            and s.definition.canonical_unit == "%"
        )
        check(
            s.total == len(s.rows) > 0 and original.total == len(original.rows),
            "No complete YoY evidence visible at cutoff",
        )
        native = {r.period_start: r for r in original.rows if r.usable}
        points = []
        for r in s.rows:
            if not r.usable:
                continue
            prior = native[shift_month(r.period_start, -12)]
            latest = native[r.period_start]
            check(
                r.availability_basis == "local_first_seen"
                and r.parent_ids == (prior.observation_id, latest.observation_id)
                and r.value == ratio(latest.value, prior.value)
                and r.period_end <= self.cutoff
                and all(p.record_class in ("published", "provider_latest") for p in (prior, latest)),
                "unverified transformation",
            )
            points.append(
                Point(
                    period=r.period_start,
                    end=r.period_end,
                    value=float(r.value),
                    available_at=r.available_at,
                    observation_id=r.observation_id,
                )
            )
        check(points, "no available input")
        step = 3 if freq == "Q" else 1
        dates = {r.period for r in points}
        t = points[0].period
        missing = []
        while t <= points[-1].period:
            if t not in dates:
                missing.append(t)
            t = shift_month(t, step)
        src = Source(
            series_id=s.definition.series_id,
            provider_code=d.provider_series_id,
            frequency=freq,
            attribution=d.attribution,
            country=iso,
            base=d.base_year,
            adjustment=d.seasonal_adjustment,
            definition_id=s.definition.definition_id,
            supplement_hash=d.supplement_hash,
            latest=points[-1].period,
            missing=tuple(missing),
            freshness=s.context.freshness,
        )
        self.cache[name] = Input(source=src, points=points)
        return self.cache[name]
