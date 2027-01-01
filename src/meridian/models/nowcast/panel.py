"""Reconstruct features from the actual information cut. Outcome reads are isolated from design."""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml

from meridian.analytics import Research
from meridian.backfill.archive import read
from meridian.ingest.contracts import check, digest, identity, shift_month
from meridian.pit.extension import ROOT, configs

from .contracts import Design, Evidence, Example, Outcome, Signal, Unavailable

CONFIG = Path("config/gdp_nowcast.yaml")
DECISION = Path("reports/07_data_coverage_decision.json")
POLICY = Path("config/point_in_time.yaml")
VINTAGES = Path("config/vintage_extension.yaml")
VERSION = "us-bridge-v1"
DAY = timedelta(days=1)


def start_of_quarter(t):
    return date(t.year, (t.month - 1) // 3 * 3 + 1, 1)


def quarter_start(value):
    if isinstance(value, str):
        value = date.fromisoformat(value)
    if type(value) is not date or value != start_of_quarter(value):
        raise Unavailable("Use a calendar quarter start such as 2026-10-01")
    return value


def yoy(values, period):
    current, prior = values.get(period), values.get(shift_month(period, -12))
    if current is None or prior is None or min(current, prior) <= 0:
        return None
    return float(100 * (current / prior - 1))


@dataclass(frozen=True)
class Levels:
    values: dict
    evidence: Evidence


def extract(series, code, cutoff):
    d = series.definition
    check(d.source == "alfred" and d.provider_series_id == code and series.total == len(series.rows))
    check(d.frequency == ("Q" if code == "GDPC1" else "M"))
    check(d.seasonal_adjustment == ("SAAR" if code == "GDPC1" else "SA"))
    check(d.period_convention == "US calendar" and d.parent_series_id is None)
    values = {}
    hashes = set()
    vintages = set()
    if not series.rows:
        raise Unavailable(f"{code} has no observations for this vintage")
    for r in series.rows:
        check(
            r.availability_basis == "verified_historical_vintage"
            and r.availability_precision == "date"
            and r.available_at == r.source_release_id == str(cutoff),
            "requires one exact ALFRED vintage",
        )
        check(
            r.period_end <= cutoff and r.period_start not in values, "future or duplicate observation"
        )
        if r.latest_vintage_on_or_before_cutoff:
            vintages.add(date.fromisoformat(r.latest_vintage_on_or_before_cutoff))
        hashes.add(r.raw_payload_id)
        values[r.period_start] = r.value if r.usable and r.status == "published" else None
    check(len(vintages) <= 1 and all(t <= cutoff for t in vintages))
    return Levels(
        values,
        Evidence(
            code=code,
            series_id=d.series_id,
            information_day=cutoff,
            provider_vintage=next(iter(vintages), None),
            units=d.unit_native,
            base=d.base_year,
            adjustment=d.seasonal_adjustment,
            raw_payloads=tuple(sorted(hashes)),
        ),
    )


def signal(q, stage, gdp, pay):
    """At M1 use prior December/March/June/September. M2 and M3 add released months only."""
    check(stage in (1, 2, 3))
    anchor = shift_month(q, stage - 2)
    dates = [shift_month(q, i) for i in range(3)]
    qtd = {t: yoy(pay, t) for t in dates if t <= anchor}
    known = {t: v for t, v in qtd.items() if v is not None}
    lag = shift_month(q, -3)
    return Signal(
        gdp_period=lag,
        gdp_yoy=yoy(gdp, lag),
        payroll_period=anchor,
        payroll_yoy=yoy(pay, anchor),
        qtd_months=tuple(known),
        qtd_mean_payroll_yoy=sum(known.values()) / len(known) if known else None,
        payroll_mask=tuple(t in known for t in dates),
    )


def examples(q, stage, gdp, pay):
    result = []
    for t in sorted(gdp):
        if t >= q:
            continue
        target = yoy(gdp, t)
        row = signal(t, stage, gdp, pay)
        if target is not None and row.gdp_yoy is not None and row.payroll_yoy is not None:
            result.append(Example(quarter=t, features=row, target=target))
    return tuple(result)


class Panel:
    def __init__(self):
        self.cfg = yaml.safe_load(CONFIG.read_bytes())
        self.rules = yaml.safe_load(POLICY.read_bytes())["methods"]["gdp_nowcast"]
        self.decision = read(DECISION)
        self.screen = {
            (r["country"], int(r["horizon"][1])): r
            for r in self.decision["matrix"]
            if r["method"] == "gdp_nowcast" and r["country"] in ("USA", "IND")
        }
        self.research = Research(snapshot_id=self.decision["snapshot_id"])
        self.snapshot = self.research.snapshot_id
        self.archive_hash = digest((ROOT / "evaluation.json").read_bytes())
        check(
            self.archive_hash == self.decision["input_manifests"][(ROOT / "evaluation.json").as_posix()]
        )
        archive = read(ROOT / "evaluation.json")
        approved = archive["observations"]
        # Never carry target values in the feature builder.
        self.eligibility = {date.fromisoformat(r["cutoff"]): r["eligible"] for r in approved}
        self.confirmed = {
            date.fromisoformat(r["quarter"]): date.fromisoformat(r["release"])
            for r in approved
            if r["release_in_provider_calendar"]
            and r["target_absent_previous_day"]
            and not r["early_outcome_visible"]
        }
        _, self.releases = configs()
        check({q: x[0] for q, x in self.releases.items()} == self.confirmed, "release map drift")
        calendars = [
            (key, item)
            for key, item in archive["inputs"].items()
            if "/fred/series/vintagedates?" in item["url"]
        ]
        check(len(calendars) == 1, "missing ALFRED release calendar")
        stem, receipt = calendars[0]
        calendar_path = ROOT / (stem + ".bin")
        check(digest(calendar_path.read_bytes()) == receipt["sha256_read"] and receipt["http"] == 200)
        dates = set(read(calendar_path)["vintage_dates"])
        check(all(str(t) in dates for t in self.confirmed.values()), "unconfirmed ALFRED release day")
        self.config_hash = identity(
            {str(p): digest(p.read_bytes()) for p in (CONFIG, POLICY, DECISION, VINTAGES)}
        )
        self.live = self.cfg["inference"]
        self.current = quarter_start(self.live["quarter"])
        self.frozen = date.fromisoformat(self.live["train_as_of"])
        self.holdout = quarter_start(self.cfg["holdout_start"])
        check(
            self.cfg["version"] == VERSION
            and self.cfg["primary"] == "ridge"
            and self.cfg["economy"] == "USA"
            and self.cfg["provider_codes"] == ["GDPC1", "PAYEMS"]
        )
        check(self.frozen in self.eligibility and self.frozen < self.current)
        check(0 < self.cfg["ridge_penalty"] <= 1)
        catalogue = {d.series_id: d for d in self.research.catalogue("USA")}
        for role, code in (("target", "GDPC1"), ("quarterly", "GDPC1"), ("monthly", "PAYEMS")):
            d = catalogue[self.cfg[role]]
            check(d.provider_series_id == code and d.parent_series_id is None)
        for stage in (1, 2, 3):
            gate = self.screen["USA", stage]
            check(
                gate["status"] == "READY_VERIFIED"
                and gate["series_id"] == self.cfg["target"]
                and gate["target"] == "YoY"
                and gate["train_min"] == self.rules["train"]
                and gate["holdout_min"] == self.rules["holdout"],
                "readiness gate changed",
            )
        self._cache = {}

    def require(self, economy, version):
        if economy == "IND":
            observations = [self.screen["IND", s]["usable_periods"] for s in (1, 2, 3)]
            raise Unavailable(
                f"India blocked: GDP/IIP overlaps {observations}, require "
                f"{self.rules['train']} training + {self.rules['holdout']} holdouts. "
                "Latest-revised levels only, no verified historical releases."
            )
        if economy != "USA" or version != VERSION:
            raise Unavailable("Unsupported economy or model version")

    def _levels(self, code, day, *, canonical=False):
        key = (code, day, canonical)
        if key not in self._cache:
            if canonical:
                sid = self.cfg["quarterly" if code == "GDPC1" else "monthly"]
                series = self.research.series("USA", sid, as_of=day)
            else:
                series = self.research.vintage(code, day)
            self._cache[key] = extract(series, code, day)
        return self._cache[key]

    def design(self, economy, quarter, cutoff, version=VERSION):
        self.require(economy, version)
        q = quarter_start(quarter)
        day = date.fromisoformat(cutoff) if isinstance(cutoff, str) else cutoff
        if type(day) is not date:
            raise Unavailable("Date-only information day required")
        if q in self.confirmed and day >= self.confirmed[q]:
            raise Unavailable("First release already available")
        if start_of_quarter(day) != q:
            raise Unavailable("Outside the supported within-quarter dates")
        stage = day.month - q.month + 1
        current = q == self.current
        if current:
            if str(day) not in self.live["cuts"] or day > self.research.review_day:
                raise Unavailable("No verified current-quarter information set on that day")
        elif (
            q not in self.releases or day != shift_month(q, stage) - DAY or day not in self.eligibility
        ):
            raise Unavailable("No archived research origin")
        train_day = self.frozen if current else day
        g, p = (self._levels(code, day, canonical=current) for code in self.cfg["provider_codes"])
        if g.values.get(q) is not None:
            raise Unavailable("Target already in the feature vintage")
        x = signal(q, stage, g.values, p.values)
        issues = []
        if x.payroll_yoy is None:
            issues.append(f"PAYEMS YoY absent for {x.payroll_period}")
        for i in range(1, self.rules["recent"] + 1):
            prior = shift_month(q, -3 * i)
            if yoy(g.values, prior) is None:
                issues.append(f"GDP YoY absent for {prior}")
            if yoy(p.values, shift_month(prior, stage - 2)) is None:
                issues.append(f"recent payroll alignment absent for {prior}")
        if issues:
            raise Unavailable(", ".join(issues))
        tg, tp = (self._levels(code, train_day) for code in self.cfg["provider_codes"])
        check(
            tg.evidence.units == g.evidence.units and tp.evidence.units == p.evidence.units,
            "reference units differ within this fit",
        )
        training = examples(q, stage, tg.values, tp.values)
        if len(training) < self.rules["train"]:
            raise Unavailable(f"Only {len(training)} complete prior quarters")
        notes = [
            "Research only. Contributions are associations. Same-vintage training history can contain known revisions."
        ]
        if current:
            notes.append(
                "Frozen September 30 training history. New features use the exact shorter canonical vintage."
            )
        if day != shift_month(q, stage) - DAY:
            notes.append("Off month-end. Evaluation used month-end origins, so timing differs.")
        return Design(
            quarter=q,
            cutoff=day,
            stage=stage,
            training_cutoff=train_day,
            features=x,
            training=training,
            inputs=(g.evidence, p.evidence),
            train_inputs=(tg.evidence, tp.evidence),
            snapshot_id=self.snapshot,
            archive_hash=self.archive_hash,
            warnings=tuple(notes),
        )

    def outcome(self, quarter, *, known_by):
        release, url = self.releases[quarter]
        if release > known_by:
            raise Unavailable("Outcome unavailable at cutoff")
        before = self._levels("GDPC1", release - DAY)
        at = self._levels("GDPC1", release)
        answer = yoy(at.values, quarter)
        check(
            before.values.get(quarter) is None
            and answer is not None
            and self.confirmed[quarter] == release,
            "first release evidence failed",
        )
        return Outcome(
            quarter=quarter,
            publication=release,
            value=answer,
            units=at.evidence.units,
            source=url,
            release_payload=at.evidence.raw_payloads[0],
            prior_day_payload=before.evidence.raw_payloads[0],
        )
