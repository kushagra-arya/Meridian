"""Approved monthly observations, exact reference dates and the one-month reporting assumption."""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

import yaml

from meridian.analytics import Research
from meridian.backfill.archive import read
from meridian.ingest.contracts import check, identity, shift_month
from meridian.pit.readiness import eligibility
from meridian.warehouse.derive import ratio

from .contracts import TARGETS, Disabled, Registry

CONFIG = Path("config/monthly_forecast.yaml")
DECISION = Path("reports/07_data_coverage_decision.json")
POLICY = Path("config/point_in_time.yaml")
TERMS = ("last", "one_month_change", "last_minus_mean3", "mean3_minus_mean12", "seasonal_minus_last")


def month_end(t):
    return shift_month(t, 1) - timedelta(days=1)


def months(start, end):
    x = start
    while x <= end:
        yield x
        x = shift_month(x, 1)


def transform(levels, mode):
    check(mode in ("YoY", "level"))
    values = {}
    for t, v in levels.items():
        result = ratio(v, levels.get(shift_month(t, -12))) if mode == "YoY" else v
        if result is not None:
            values[t] = float(result)
    return values


def features(y, levels, origin, h, *, index):
    """Information at month o is capped at o-1, even in historical training examples."""
    check(h in (1, 3, 6) and origin.day == 1)
    tail = [y.get(shift_month(origin, -i)) for i in range(1, 13)]
    denominator = shift_month(origin, h - 12)
    if None in tail or denominator not in y:
        return None
    last = tail[0]
    x = (
        last,
        last - tail[1],
        last - fmean(tail[:3]),
        fmean(tail[:3]) - fmean(tail),
        y[denominator] - last,
    )
    if index:
        anchor = ratio(levels.get(shift_month(origin, -1)), levels.get(denominator))
        if anchor is None:
            return None
        # Known base effect under a flat future level. Never use the realized future numerator.
        x += (float(anchor) - last,)
    return x


@dataclass(frozen=True)
class Example:
    origin: date
    target: date
    x: tuple[float, ...]
    actual: float


@dataclass(frozen=True)
class Window:
    origin: date
    h: int
    x: tuple[float, ...]
    series: tuple[tuple[date, float], ...]
    pairs: tuple[Example, ...]
    terms: tuple[str, ...]

    @property
    def target(self):
        return shift_month(self.origin, self.h)


class History:
    def __init__(self, registry, y, levels, h):
        self.registry = registry
        self.h = h
        self.y = y
        self.levels = levels
        self.index = registry.transform == "YoY"
        self.terms = TERMS + (("flat_level_base_effect",) if self.index else ())
        self.ordered = tuple(sorted(y.items()))
        # Pairs are materialized once. Training receives only pairs whose labels predate the origin.
        self.examples = {}
        for target, value in self.ordered:
            origin = shift_month(target, -h)
            x = features(y, levels, origin, h, index=self.index)
            if x is not None:
                self.examples[origin] = Example(origin, target, x, value)

    def window(self, origin, minimum):
        series = tuple((t, v) for t, v in self.ordered if t < origin)
        if len(series) < minimum:
            raise Disabled("Insufficient prior observations")
        x = features(self.y, self.levels, origin, self.h, index=self.index)
        if x is None:
            missing = [
                str(shift_month(origin, -i))[:7]
                for i in range(1, 13)
                if shift_month(origin, -i) not in self.y
            ]
            raise Disabled("Recent 12-month or seasonal input unavailable: " + ", ".join(missing))
        pairs = tuple(e for e in self.examples.values() if e.target < origin)
        if len(pairs) < 30:
            raise Disabled("Insufficient direct training pairs")
        check(series[-1][0] == shift_month(origin, -1) and pairs[-1].target <= series[-1][0])
        return Window(origin, self.h, x, series, pairs, self.terms)

    def live_window(self):
        r = self.registry
        if r.freshness != "within_window":
            raise Disabled(f"Input freshness is {r.freshness}")
        o = r.review_day.replace(day=1)
        if r.end >= o:
            raise Disabled("Latest observation overlaps origin month. Review timing.")
        return self.window(o, r.train_min)


class Catalogue:
    def __init__(self):
        self.cfg = yaml.safe_load(CONFIG.read_bytes())
        self.policy = yaml.safe_load(POLICY.read_bytes())
        self.decision = read(DECISION)
        self.db = Research(snapshot_id=self.decision["snapshot_id"])
        check(
            self.cfg["horizons"] == [1, 3, 6]
            and self.cfg["embargo_months"] == self.policy["pseudo"]["fred"]["M"] == 1
        )
        check(tuple(self.cfg["targets"]) == TARGETS)
        self._series = {}

    def require(self, name, h):
        if name not in TARGETS or type(h) is not int or h not in self.cfg["horizons"]:
            raise Disabled(
                "Unapproved target or horizon. Monthly 1, 3 and 6 only. No next-quarter GDP gate."
            )
        cfg = self.cfg["targets"][name]
        rows = [
            r
            for r in self.decision["matrix"]
            if r["method"] == cfg["method"]
            and r["country"] == cfg["country"]
            and r["horizon"] == f"{h}M"
        ]
        if len(rows) != 1 or rows[0]["status"] != "READY_PSEUDO_REALTIME":
            raise Disabled("No approved monthly evaluation gate")
        gate = rows[0]
        check(
            (gate["series_id"], gate["frequency"], gate["target"])
            == (cfg["series"], "M", cfg["transform"])
        )
        return cfg, gate

    def load(self, name, h):
        cfg, gate = self.require(name, h)
        if name not in self._series:
            self._series[name] = self._load(name, cfg, gate)
        reg, y, levels = self._series[name]
        policy = self.policy["methods"][reg.method]
        check(
            reg.train_min == gate["train_min"]
            and reg.holdout_min == gate["holdout_min"]
            and reg.usable == gate["usable_periods"]
            and reg.end.isoformat() == gate["end"]
        )
        origins = eligibility(y, {}, reg.method, h, policy)
        check(
            len(origins) == gate["pseudo_origins"]
            and len(origins) >= reg.holdout_min
            and str(origins[-1][0]) == gate["last_pseudo"],
            "readiness count drift",
        )
        return History(reg, y, levels, h)

    def _load(self, name, cfg, gate):
        country = cfg["country"]
        sid = cfg["series"]
        s = self.db.series(
            country, sid, frequency="M", transformation="native", as_of=self.db.review_day
        )
        d = s.definition
        check(
            s.total == len(s.rows)
            and d.source in ("mospi", "fred")
            and d.base_year == cfg["base"]
            and d.seasonal_adjustment == cfg["adjustment"]
            and d.provider_series_id == cfg["provider_code"]
        )
        check(d.measure_kind == ("index" if cfg["transform"] == "YoY" else "percent_rate"))
        check(
            all(
                r.record_class in ("provider_latest", "published", "missing")
                and r.availability_basis == "local_first_seen"
                for r in s.rows
            ),
            "unsupported source status",
        )
        levels = {r.period_start: r.value for r in s.rows if r.usable}
        y = transform(levels, cfg["transform"])
        result = (
            s
            if cfg["transform"] == "level"
            else self.db.series(
                country, sid, frequency="M", transformation="yoy", as_of=self.db.review_day
            )
        )
        check(
            y == {r.period_start: float(r.value) for r in result.rows if r.usable},
            "registered transformation disagrees with native levels",
        )
        policy = self.policy["methods"][cfg["method"]]
        check(policy["recent"] == 12 and gate["longest_segment"] >= policy["train"])
        warnings = [
            "Pseudo-real-time evaluation uses latest revisions with an assumed one-month embargo."
        ]
        if "break_month" in cfg:
            check(d.supplement_hash and any("official_back_series" in r.quality_flags for r in s.rows))
            warnings.append(
                "Official linked headline CPI. January 2025 basket change. No separate current-basket validation."
            )
        if cfg["transform"] == "level":
            check(all(0 <= v <= 100 for v in y.values()))
        else:
            check(all(v > 0 for v in levels.values()))
        missing = tuple(t for t in months(min(y), max(y)) if t not in y)
        if missing:
            warnings.append("Missing target months retained. Exact lag windows are required.")
        reg = Registry(
            name=name,
            country=country,
            method=cfg["method"],
            series_id=sid,
            source=d.source,
            provider_code=d.provider_series_id,
            attribution=d.attribution,
            transform=cfg["transform"],
            unit=result.definition.canonical_unit,
            native_unit=d.unit_native,
            base=d.base_year,
            adjustment=d.seasonal_adjustment,
            break_month=cfg.get("break_month"),
            definition_id=d.definition_id,
            supplement_hash=d.supplement_hash,
            snapshot_id=self.db.snapshot_id,
            fingerprint=identity(
                d.definition_id,
                [
                    (
                        r.period_start,
                        r.value,
                        r.record_class,
                        r.is_partial,
                        r.metadata_version,
                        r.quality_flags,
                    )
                    for r in s.rows
                ],
            ),
            review_day=self.db.review_day,
            start=min(y),
            end=max(y),
            usable=len(y),
            missing=missing,
            availability="local_first_seen",
            train_min=policy["train"],
            holdout_min=policy["holdout"],
            recent=policy["recent"],
            freshness=result.context.freshness,
            warnings=tuple(warnings),
        )
        return reg, y, levels
