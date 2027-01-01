"""Read-only snapshot boundary. One immutable in-memory generation per worker."""

from collections import Counter, deque
from dataclasses import replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import numpy as np
from fastapi import Request
from starlette.exceptions import HTTPException

from meridian.analytics import Research
from meridian.analytics.types import Definition
from meridian.backfill.archive import read
from meridian.ingest.contracts import digest, identity, shift_month
from meridian.models.breaks import Study as BreakStudy
from meridian.models.inflation import Panel as CPI
from meridian.models.regimes import Result as Regimes
from meridian.models.scenarios.contracts import Spec, Step
from meridian.models.scenarios.data import Panel
from meridian.models.scenarios.model import paths, ranges, simulate
from meridian.pit.access import History
from meridian.pit.journal import previous_points
from meridian.warehouse import build
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .contracts import Data, State
from .inflation_history import HISTORY_POINTER, load_history
from .registry import POINTER, load_registry, pinned_bundle

OPERATIONS = Path("data/operations")
LIMITS = {
    "fred": "Latest revisions. Credit originators and FRED. Review redistribution terms.",
    "alfred": "Sampled information days only.",
    "imf": "Annual WEO edition. Staff and forward estimates remain distinct.",
    "wdi": "Annual national reporting calendars may differ.",
    "mospi": "Legacy series plus a separately reviewed latest-revised supplement.",
    "mospi-release": "Manual, sparse official release tables.",
    "oecd": "Selected CLI data only. Redistribution subject to provider terms.",
    "rbi": "Manual extracts only. No automated DBIE source.",
}


class Coverage(Data):
    definition: Definition
    start: date | None
    end: date | None
    periods: int
    usable: int
    nulls: int
    partial: int
    freshness: str


class Quality(Data):
    series_id: str
    source: str
    country_iso3: str
    frequency: str
    rows: int
    distinct_periods: int
    nulls: int
    gaps: int
    duplicate_keys: int
    partial_periods: int
    stale_status: str
    stale_after_days: int | None
    unit_consistent: bool
    severity: str
    latest_period: date | None
    quarantine_count: int


class SourceHealth(Data):
    provider: str
    mode: str
    status: State
    last_check: date | None
    last_complete: date | None
    series: int
    stale: int
    failed: int
    limitation: str
    refresh_result: str


class Run(Data):
    run_id: str
    kind: str
    source: str | None = None
    result: str
    finished: datetime | None
    records: int | None = None
    requests: int | None = None


class Simulation(Data):
    type: str = "conditional_simulation"
    model_id: str
    cutoff: date
    unit: str = "Real GDP YoY percent and differences in percentage points"
    assumptions: tuple[str, ...]
    spec: Spec
    steps: tuple[Step, ...]
    reference: dict


class Limiter:
    def __init__(self, maximum=8):
        self.timestamps = deque()
        self.lock = Lock()
        self.maximum = maximum

    def take(self):
        with self.lock:
            now = monotonic()
            while self.timestamps and now - self.timestamps[0] >= 60:
                self.timestamps.popleft()
            if len(self.timestamps) >= self.maximum:
                raise HTTPException(
                    429, "Scenario budget reached", headers={"Retry-After": "60"}
                )
            self.timestamps.append(now)


class Snapshot:
    def __init__(self):
        self.db = Research()
        self.sid = self.db.snapshot_id
        self.day = self.db.review_day
        self.errors = []
        self.inflation_history = {}
        try:
            self.inflation_history = load_history()
        except (OSError, ValueError, TypeError, KeyError):
            self.errors.append("inflation_history_unavailable")
        self.registry = None
        self.registry_id = None
        self.regimes = None
        self.breaks = {}
        self.cpi = {}
        self.scenario_lock = Lock()
        self.simulate = lru_cache(maxsize=32)(self._simulate)
        self.coverage = {}
        # Query strings and fragments need not leave the trusted data boundary.
        for d in self.db.catalogue():
            url = urlsplit(d.source_url)
            public = (
                "https://" + url.hostname + url.path
                if url.scheme == "https" and url.hostname
                else ""
            )
            clean = replace(d, source_url=public)
            self.db._definitions[d.series_id] = clean
            s = self.db._series(d.country_iso3, d.series_id)
            self.coverage[d.series_id] = Coverage(
                definition=clean,
                start=s.rows[0].period_start if s.rows else None,
                end=s.context.latest_period,
                periods=s.total,
                usable=sum(x.usable for x in s.rows),
                nulls=sum(x.value is None for x in s.rows),
                partial=sum(x.is_partial for x in s.rows),
                freshness=s.context.freshness,
            )
        self.quality = []
        self.runs = []
        folder = build.ROOT / "snapshots" / self.sid
        with connect(folder) as db:
            for row in records(db, "SELECT * FROM source_quality ORDER BY series_id"):
                if row["series_id"] not in self.coverage:
                    continue
                self.quality.append(
                    Quality(**{k: row[k] for k in Quality.model_fields})
                )
            for row in records(
                db,
                "SELECT run_id,source,state AS result,completed_at::varchar AS finished,records FROM ingestion_runs ORDER BY completed_at DESC,run_id",
            ):
                if row["finished"]:
                    row["finished"] = datetime.fromisoformat(row["finished"])
                self.runs.append(Run(kind="collection", **row))
        self.last_collection = max(
            (r.finished for r in self.runs if r.finished and r.result == "success"),
            default=None,
        )
        self.operational()
        try:
            self.registry_id = read(POINTER)["registry_id"]
            self.registry = load_registry(self.registry_id)
        except (OSError, KeyError, TypeError, ValueError):
            self.errors.append("registry_missing_or_invalid")
        if self.registry and self.registry.snapshot_id == self.sid:
            try:
                structure = pinned_bundle(
                    "structure", self.registry.study_hashes["structure"]
                )
                regime = Regimes.model_validate(structure["regimes"])
                studies = [BreakStudy.model_validate(x) for x in structure["breaks"]]
                if any(
                    r.provenance.snapshot_id != self.sid for r in [regime, *studies]
                ):
                    raise ValueError("unmatched bundle")
                self.regimes = regime
                self.breaks = {r.target: r for r in studies}
            except (OSError, KeyError, TypeError, ValueError):
                self.errors.append("structure_unavailable")
            try:
                bundle = pinned_bundle(
                    "inflation", self.registry.study_hashes["inflation"]
                )
                self.cpi = {
                    k: CPI.model_validate(v)
                    for k, v in bundle.items()
                    if v["snapshot_id"] == self.sid
                }
            except (OSError, KeyError, TypeError, ValueError):
                self.errors.append("inflation_unavailable")
        elif self.registry:
            self.errors.append("registry_snapshot_stale")
        self.revisions = {}
        points = [p for group in self.db._raw.values() for p, _ in group]
        try:
            previous = previous_points(self.db._meta, points)
        except (OSError, ValueError, KeyError):
            self.errors.append("prior_snapshots_unavailable")
            previous = []
        self.pit = History([p for p in previous if p.series_id in self.coverage] + points, {})

    def operational(self):
        refresh = []
        self.sources = []
        self.last_refresh = None
        try:
            state = read(OPERATIONS / "state.json")
            if state["snapshot"] != self.sid:
                self.errors.append("refresh_snapshot_mismatch")
            for f in (OPERATIONS / "runs").glob("*/result.json"):
                r = read(f)
                refresh.append(
                    Run(
                        run_id=r["run_id"],
                        kind="refresh",
                        finished=r["finished"],
                        result="success"
                        if not r["exit_code"]
                        else "warning"
                        if r["exit_code"] == 1
                        else "error",
                        requests=r["requests"],
                    )
                )
            refresh.sort(key=lambda r: r.finished, reverse=True)
            if refresh:
                self.last_refresh = refresh[0].finished
                if refresh[0].result != "success":
                    self.errors.append("last_refresh_incomplete")
            self.runs = refresh + self.runs
            health = read(Path("reports/data_readiness.json"))["health"]
            for name, limitation in LIMITS.items():
                cfg = health[name]
                latest = state["sources"].get(name, {})
                failed = sum(sid in self.coverage for sid in latest.get("failed", []))
                counts = Counter(
                    q.freshness
                    for q in self.coverage.values()
                    if q.definition.source == name
                )
                mode = cfg["mode"]
                status = (
                    "error"
                    if failed
                    else "stale"
                    if counts["stale"]
                    else "partial"
                    if mode != "automated"
                    else "ready"
                )
                self.sources.append(
                    SourceHealth(
                        provider=name,
                        mode=mode,
                        status=status,
                        series=sum(counts.values()),
                        refresh_result=latest.get("last_result", cfg["status"]),
                        stale=counts["stale"],
                        failed=failed,
                        limitation=limitation,
                        last_check=latest.get("last_check", cfg["last_check"]),
                        last_complete=latest.get("last_complete", cfg["last_complete"]),
                    )
                )
        except (OSError, ValueError, TypeError, KeyError):
            self.errors.append("refresh_status_unavailable")

    def get_registry(self):
        if not self.registry:
            raise HTTPException(503, "Registry unavailable")
        return self.registry

    def _simulate(self, snapshot_id, model_id, cutoff, spec):
        state = self.registry.scenario
        r = state.reference
        panel = Panel(
            state.quarters,
            np.asarray(state.levels),
            r.bridge_quarter,
            r.cutoff,
            r.anchor_month,
            state.anchor,
        )
        baseline, alt, notes = paths(panel, spec, state.configuration)
        b = np.asarray(state.coefficients)
        noise = state.noise if spec.horizon == 4 else state.short_noise
        if not noise:
            raise HTTPException(503, "Scenario index requires refresh")
        innovations = np.asarray(noise)[:, : spec.horizon + 1]
        a = simulate(panel, r.estimate.coefficients, baseline)[0]
        c = simulate(panel, r.estimate.coefficients, alt)[0]
        x = simulate(panel, b, baseline, innovations=innovations)
        y = simulate(panel, b, alt, innovations=innovations)
        first, second, delta = ranges(a, x), ranges(c, y), ranges(c - a, y - x)
        steps = []
        for j in range(1, spec.horizon + 1):
            q = shift_month(r.bridge_quarter, 3 * j)
            steps.append(
                Step(
                    horizon=j,
                    quarter=q,
                    exposure_month=shift_month(q, -1),
                    baseline_funds_pct=baseline[j - 1, 1],
                    scenario_funds_pct=alt[j - 1, 1],
                    baseline_payroll_yoy=baseline[j - 1, 0],
                    scenario_payroll_yoy=alt[j - 1, 0],
                    baseline=first[j],
                    scenario=second[j],
                    delta_pp=delta[j],
                )
            )
        return Simulation(
            model_id=model_id,
            cutoff=cutoff,
            assumptions=r.assumptions,
            spec=spec,
            steps=steps,
            reference={
                "training_end": r.estimate.last_target,
                "version": r.model_version,
                "bootstrap": r.bootstrap,
                "limits": r.limits,
                "sources": r.sources,
            },
        ), [*r.warnings, *notes]


def generation():
    def stamp(path):
        return digest(path.read_bytes()) if path.exists() else None

    return tuple(
        stamp(p)
        for p in (
            build.POINTER,
            POINTER,
            OPERATIONS / "state.json",
            ROOT_FAILURE,
            HISTORY_POINTER,
        )
    )


ROOT_FAILURE = POINTER.parent / "batch_status.json"


class Store:
    def __init__(self):
        self.lock = Lock()
        self.limiter = Limiter()
        self.loaded = None
        self.token = None
        self.reload_failed = False

    def current(self):
        with self.lock:
            token = generation()
            if token != self.token or self.loaded is None:
                try:
                    new = Snapshot()
                    if token != generation() or (
                        not new.registry and self.loaded and self.loaded.registry
                    ):
                        raise ValueError("incomplete reload")
                    if (
                        ROOT_FAILURE.exists()
                        and read(ROOT_FAILURE).get("status") == "failed"
                    ):
                        new.errors.append("batch_failed")
                    new.generation_id = identity(token)
                    self.loaded = new
                    self.reload_failed = False
                except Exception:  # noqa: BLE001 - keep the last complete generation on any reload failure
                    self.reload_failed = True
                    if self.loaded is None:
                        raise HTTPException(
                            503, "No verified snapshot available"
                        ) from None
                self.token = token
            return self.loaded


def current(request: Request) -> Snapshot:
    snapshot = request.app.state.store.current()
    request.state.generation_id = snapshot.generation_id
    return snapshot


def reply(s, data, status="ready", warnings=(), total=None, next_offset=None):
    return {
        "status": status,
        "snapshot_id": s.sid,
        "data": data,
        "warnings": warnings,
        "total": total,
        "next_offset": next_offset,
    }


def page(s, rows, offset, limit, status="ready", warnings=()):
    n = len(rows)
    return reply(
        s,
        rows[offset : offset + limit],
        status if n else "missing",
        warnings,
        n,
        offset + limit if offset + limit < n else None,
    )
