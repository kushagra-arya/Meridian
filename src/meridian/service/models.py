"""Evaluation lab, dated issues, analytical results and bounded in-memory scenarios."""

import csv
import io
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

from meridian.models.breaks import Study as BreakStudy
from meridian.models.inflation import Month
from meridian.models.regimes import Result as Regimes
from meridian.models.scenarios.contracts import Limit as ShockLimit
from meridian.models.scenarios.contracts import Spec

from .contracts import Envelope, Match, Model, Origin, PredictionRecord, compare
from .data import DB, Country, Limit, Name, Offset, Sha
from .inflation_history import InflationHistory
from .runtime import Simulation, page, reply

router = APIRouter()
Task = Literal["nowcast", "monthly", "scenario"]
Stage = Annotated[int, Query(ge=1, le=3)]
Horizon = Annotated[int, Query(ge=1, le=6)]


def registry_state(s):
    return "stale" if s.get_registry().snapshot_id != s.sid or "batch_failed" in s.errors else "ready"


def model_rows(s, country, target, task, stage, horizon, history):
    return [
        m
        for m in s.get_registry().models.values()
        if (history or m.active)
        and (not country or m.country == country)
        and (not target or m.target == target)
        and (not task or task == m.task)
        and (not stage or m.stage == stage)
        and (not horizon or m.horizon == horizon)
    ]


@router.get("/models")
def models(
    s: DB,
    country: Country | None = None,
    target: Name | None = None,
    task: Task | None = None,
    stage: Stage | None = None,
    horizon: Horizon | None = None,
    history: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[Model]]:
    rows = model_rows(s, country, target, task, stage, horizon, history)
    return page(s, rows, offset, limit, registry_state(s))


@router.get("/models/detail")
def model(s: DB, model_id: Sha) -> Envelope[Model]:
    m = s.get_registry().models.get(model_id)
    if not m:
        raise HTTPException(404, "Model not indexed")
    return reply(
        s, m, "stale" if registry_state(s) == "stale" or not m.active else m.status, m.warnings
    )


@router.get("/backtests")
def backtests(
    s: DB,
    model_id: Sha,
    split: Literal["development", "validation", "calibration", "test"] | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[Origin]]:
    reg = s.get_registry()
    if model_id not in reg.models:
        raise HTTPException(404, "Model not indexed")
    if start and end and start > end:
        raise HTTPException(422, "Reversed evaluation dates")
    rows = [
        r
        for r in reg.history[model_id]
        if (not split or r.split == split)
        and (not start or start <= r.cutoff)
        and (not end or r.cutoff <= end)
    ]
    m = reg.models[model_id]
    return page(s, rows, offset, limit, registry_state(s), [m.basis, m.definition, *m.warnings])


@router.get("/backtests/compare")
def matched(s: DB, left: Sha, right: Sha) -> Envelope[Match]:
    reg = s.get_registry()
    if left not in reg.models or right not in reg.models:
        raise HTTPException(404, "Model not indexed")
    try:
        match = compare(reg, left, right)
    except ValueError:
        raise HTTPException(
            409, "Incompatible targets, evaluation bases, stages, horizons or actuals"
        ) from None
    warnings = ["Only shared test origins and identical outcomes included."]
    if any(match.omitted):
        warnings.append("Unmatched origins excluded.")
    return reply(s, match, registry_state(s), warnings)


def issued(s, country, target, task, stage, horizon, history, cutoff, limit, offset):
    records = model_rows(s, country, target, task, stage, horizon, history)
    if not records:
        return reply(s, [], "unsupported", ["No approved model for this selection."])
    ids = {m.model_id for m in records}
    rows = sorted(
        (r for r in s.registry.predictions if r.model_id in ids and (not cutoff or r.cutoff <= cutoff)),
        key=lambda r: r.cutoff,
        reverse=True,
    )
    warnings = []
    if any(m.inference_status == "missing" for m in records):
        warnings.extend(
            dict.fromkeys(
                note for m in records if m.inference_status == "missing" for note in m.warnings
            )
        )
    if task == "nowcast":
        warnings.append(
            "Reconstructed historical information dates. No claim of contemporaneous issuance."
        )
    else:
        warnings.append("Model validation is pseudo-real-time using latest revisions.")
    if not rows:
        return reply(s, [], "missing", warnings)
    if registry_state(s) == "stale":
        state = "stale"
        warnings.append("Last successful outputs only. Check model snapshot and cutoffs.")
    elif any(m.inference_status == "missing" for m in records):
        state = "partial"
    elif any(r.status == "experimental" for r in rows):
        state = "experimental"
    else:
        state = "ready"
    return page(s, rows, offset, limit, state, warnings)


@router.get("/nowcasts")
def nowcasts(
    s: DB,
    country: Country = "USA",
    stage: Stage | None = None,
    cutoff: date | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[PredictionRecord]]:
    return issued(s, country, "real_gdp_yoy", "nowcast", stage, None, False, cutoff, limit, offset)


@router.get("/forecasts")
def forecasts(
    s: DB,
    country: Country | None = None,
    target: Name | None = None,
    horizon: Horizon | None = None,
    history: bool = False,
    cutoff: date | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[PredictionRecord]]:
    return issued(s, country, target, "monthly", None, horizon, history, cutoff, limit, offset)


@router.get("/regimes")
def regimes(s: DB, country: Country = "USA") -> Envelope[Regimes]:
    if country != "USA":
        return reply(s, None, "unsupported", ["Insufficient approved quarterly GDP and CPI overlap."])
    if not s.regimes:
        return reply(s, None, "missing", ["No validated regime study for this snapshot."])
    return reply(
        s, s.regimes, "partial" if not s.regimes.centers else "experimental", s.regimes.warnings
    )


@router.get("/breaks")
def breaks(s: DB, target: Name) -> Envelope[BreakStudy]:
    study = s.breaks.get(target)
    if not study:
        return reply(
            s, None, "unsupported" if target not in ("ind_cpi", "usa_cpi", "usa_gdp") else "missing"
        )
    return reply(
        s,
        study,
        "partial" if any(not t.used for t in study.segments) else "experimental",
        study.warnings,
    )


@router.get("/inflation/history")
def inflation_history(s: DB, country: Country) -> Envelope[list[InflationHistory]]:
    rows = s.inflation_history.get(country, [])
    return reply(s, rows, "ready" if rows else "missing")


@router.get("/inflation/decomposition")
def inflation(s: DB, country: Country, period: date | None = None) -> Envelope[Month]:
    panel = s.cpi.get(country)
    if not panel:
        return reply(s, None, "unsupported" if country not in ("USA", "IND") else "missing")
    if period and period.day != 1:
        raise HTTPException(422, "Use the first day of the reference month")
    row = next((m for m in reversed(panel.history) if period is None or m.period == period), None)
    if not row:
        return reply(s, None, "missing")
    return reply(s, row, "ready" if row.period in panel.supported_yoy else "partial", row.flags)


@router.post("/scenarios")
def scenarios(s: DB, request: Request, spec: Spec) -> Envelope[Simulation]:
    if spec.economy != "USA":
        return reply(s, None, "unsupported", ["India has insufficient aligned historical exposures."])
    state = s.get_registry().scenario
    if not state or registry_state(s) == "stale" or request.app.state.store.reload_failed:
        return reply(s, None, "unsupported", ["No current validated scenario model."])
    request.app.state.store.limiter.take()
    if not s.scenario_lock.acquire(blocking=False):
        raise HTTPException(429, "Scenario already running", headers={"Retry-After": "1"})
    try:
        data, notes = s.simulate(s.sid, state.reference.model_id, state.reference.cutoff, spec)
        return reply(s, data, "experimental", notes)
    finally:
        s.scenario_lock.release()


@router.get("/scenarios")
def bounds(s: DB, country: Country = "USA") -> Envelope[dict[str, ShockLimit]]:
    state = s.get_registry().scenario
    if country != "USA" or not state or registry_state(s) == "stale":
        return reply(s, None, "unsupported", ["No current validated scenario model."])
    return reply(
        s,
        state.reference.limits,
        "experimental",
        [
            "Offsets in percentage points. Single-variable paths only. No causal interpretation.",
            "Cutoff " + str(state.reference.cutoff),
        ],
    )


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.get(
    "/exports/{dataset}",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def export(
    s: DB,
    dataset: Literal["coverage", "metrics"],
    country: Country | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> Response:
    # Aggregate metadata and evaluated model scores only. No provider observation exports.
    if dataset == "coverage":
        rows = [
            {
                "country": c.definition.country_iso3,
                "series_id": c.definition.series_id,
                "source": c.definition.attribution,
                "method": c.definition.transformation,
                "frequency": c.definition.frequency,
                "unit": c.definition.canonical_unit,
                "usable": c.usable,
                "first": c.start,
                "last": c.end,
                "snapshot": s.sid,
            }
            for c in s.coverage.values()
            if not country or c.definition.country_iso3 == country
        ]
    else:
        rows = [
            {
                "country": m.country,
                "target": m.target,
                "model_id": m.model_id,
                "method": m.family,
                "stage": m.stage,
                "horizon": m.horizon,
                "version": m.version,
                "basis": m.basis,
                "evaluation": m.definition,
                "artifact": m.evaluation_id,
                "snapshot": m.snapshot_id,
                "n": m.scores.n,
                "mae": m.scores.mae,
                "rmse": m.scores.rmse,
                "bias": m.scores.bias,
                "status": m.status if registry_state(s) == "ready" else "stale",
            }
            for m in model_rows(s, country, None, None, None, None, False)
        ]
    if not rows:
        raise HTTPException(404, "No matching export")
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(rows[0].keys())
    for row in rows[offset : offset + limit]:
        w.writerow([safe_cell(v) for v in row.values()])
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="meridian-{dataset}.csv"',
            "X-Total-Count": str(len(rows)),
        },
    )
