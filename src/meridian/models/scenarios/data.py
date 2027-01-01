"""Release-aware snapshot input and conservative hypothetical historical folds."""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import yaml

from meridian.analytics import Research
from meridian.backfill.archive import read
from meridian.ingest.contracts import check, identity, shift_month

from .contracts import Source, Unavailable

CONFIG = Path("config/scenarios.yaml")
EXAMPLES = Path("config/scenario_examples.json")
NAMES = ("gdp", "payroll", "funds")


def close(q):
    return shift_month(q, 3) - timedelta(days=1)


@dataclass(frozen=True)
class Panel:
    # Each row contains a quarter's GDP and its final calendar month's two exposures.
    quarters: tuple[date, ...]
    levels: np.ndarray
    current: date
    cutoff: date
    anchor_month: date
    anchor: tuple[float, float]


class Archive:
    def __init__(self):
        self.cfg = yaml.safe_load(CONFIG.read_bytes())
        self.policy = yaml.safe_load(Path("config/point_in_time.yaml").read_bytes())["methods"][
            "scenarios"
        ]
        decision = read(Path("reports/07_data_coverage_decision.json"))
        self.gates = {r["country"]: r for r in decision["matrix"] if r["method"] == "scenarios"}
        self.db = Research(snapshot_id=decision["snapshot_id"])
        self.snapshot = self.db.snapshot_id
        self.cutoff = self.db.review_day
        self.sources = []
        self.monthly = {}
        self.lineage = []
        self.minimum = self.policy["train"]
        self.holdout = self.policy["holdout"]
        self.india = self._india()

    def _india(self):
        data = [
            self.db.series("IND", sid, as_of=self.cutoff)
            for sid in (
                "mospi.IND.real_gdp_2022_23_current.yoy",
                "mospi.IND.iip_overall_2022_23.yoy",
                "rbi.IND.scb_credit_growth",
            )
        ]
        g, ip, credit = (sum(r.usable for r in s.rows) for s in data)
        return (
            f"India unavailable. {g} quarterly GDP YoY, {ip} monthly total IIP YoY and "
            f"{credit} fortnightly credit growth observations. {self.gates['IND']['usable_periods']} "
            f"approved alignments. Need {self.minimum} training and {self.holdout} holdouts."
        )

    def prepare(self):
        gate = self.gates["USA"]
        if gate["status"] not in ("CONDITIONAL", "READY_PSEUDO_REALTIME"):
            raise Unavailable("US scenario gate unavailable")
        check(self.cfg["series"]["gdp"][0] == gate["series_id"] + ".yoy")
        check(self.minimum == gate["train_min"] and self.holdout == gate["holdout_min"])
        for name in NAMES:
            sid, code, freq, unit, base, adj = self.cfg["series"][name]
            s = self.db.series("USA", sid, as_of=self.cutoff, frequency=freq)
            d = s.definition
            native = self.db.series("USA", d.parent_series_id or sid, as_of=self.cutoff)
            check(
                d.provider_series_id == code
                and d.source == "fred"
                and d.canonical_unit == unit
                and d.base_year == base
                and native.definition.seasonal_adjustment == adj
                and d.period_convention == "US calendar"
            )
            if s.total != len(s.rows) or not s.rows or s.context.freshness != "within_window":
                raise Unavailable("No fresh complete source slice for " + sid)
            check(
                all(
                    r.availability_basis == "local_first_seen"
                    and r.record_class in ("derived", "published", "missing")
                    and r.period_end <= self.cutoff
                    for r in s.rows
                )
            )
            check(
                (name == "funds" and d.measure_kind == "percent_rate")
                or (name != "funds" and d.transformation == "yoy")
            )
            values = {r.period_start: float(r.value) for r in s.rows if r.usable}
            step = 3 if freq == "Q" else 1
            month_span = (
                (max(values).year - min(values).year) * 12 + max(values).month - min(values).month
            )
            gaps = 1 + month_span // step - len(values)
            self.sources.append(
                Source(
                    series_id=sid,
                    code=code,
                    frequency=freq,
                    unit=unit,
                    base=base,
                    adjustment=adj,
                    attribution=d.attribution,
                    start=min(values),
                    end=max(values),
                    observed=len(values),
                    missing=gaps,
                    definition_id=d.definition_id,
                    availability_basis="local_first_seen",
                )
            )
            self.monthly[name] = values
            self.lineage.append(identity([(r.period_start, r.observation_id, r.value) for r in s.rows]))
        self.dates = tuple(sorted(self.monthly["gdp"]))
        if len(self.dates) - 1 != gate["usable_periods"] or any(s.missing for s in self.sources):
            raise Unavailable("Review changed cadence or historical gaps before estimation")
        if len(self.dates) - 1 < self.minimum + self.holdout:
            raise Unavailable("Insufficient aligned GDP history")
        self.current = shift_month(self.dates[-1], 3)
        if (
            not (self.current <= self.cutoff <= close(self.current))
            or self.cutoff.month != self.current.month + 2
        ):
            raise Unavailable("Requires a third-month cutoff with prior GDP released")
        self.panel(self.current)

    def panel(self, q):
        """Return a censored copy. No current GDP, current third month or future observations."""
        check(q in self.dates or q == self.current)
        dates = tuple(t for t in self.dates if t < q)
        if len(dates) - 1 < self.minimum or shift_month(dates[-1], 3) != q:
            raise Unavailable("Insufficient prior quarters")
        g, p, f = (self.monthly[k] for k in NAMES)
        anchor = shift_month(q, 1)
        try:
            data = np.asarray([[g[t], p[shift_month(t, 2)], f[shift_month(t, 2)]] for t in dates])
            state = (p[anchor], f[anchor])
        except KeyError as exc:
            raise Unavailable("Missing exact calendar exposure") from exc
        check(np.isfinite(data).all() and np.isfinite(state).all())
        return Panel(dates, data, q, self.cutoff if q == self.current else close(q), anchor, state)
