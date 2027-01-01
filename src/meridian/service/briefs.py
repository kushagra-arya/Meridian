"""Local research brief. No caller-supplied data, URLs, HTML, paths or templates."""

from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from meridian.ingest.contracts import Digest
from meridian.models.scenarios.contracts import Spec

from .contracts import Data
from .data import DB
from .models import registry_state, scenarios
from .perspectives import Assumptions

router = APIRouter()
_writer = Lock()


class BriefRequest(Data):
    scope: Literal["USA", "IND", "both"]
    snapshot_id: Digest
    registry_id: Digest
    scenario: Spec | None = None
    perspectives: dict[Literal["USA", "IND"], Assumptions] | None = None


@router.post(
    "/reports/brief",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/pdf": {"schema": {"type": "string", "format": "binary"}}
            }
        },
    },
)
def brief(s: DB, request: Request, options: BriefRequest):
    if (
        s.sid != options.snapshot_id
        or s.registry_id != options.registry_id
        or request.app.state.store.reload_failed
        or registry_state(s) != "ready"
    ):
        raise HTTPException(409, "Refresh before generating a report")
    if not _writer.acquire(blocking=False):
        raise HTTPException(
            429, "Another report is being prepared", headers={"Retry-After": "3"}
        )
    try:
        from .report import render

        simulation = None
        if options.scenario:
            if options.scope == "IND" or options.scenario.economy != "USA":
                raise HTTPException(422, "Incompatible scenario scope")
            simulation = scenarios(s, request, options.scenario)["data"]
            if not simulation:
                raise HTTPException(409, "Scenario not supported")
        body = render(s, options.scope, simulation, options.perspectives)
        name = f"Meridian-{options.scope}.pdf"
        return Response(
            body,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
    finally:
        _writer.release()
