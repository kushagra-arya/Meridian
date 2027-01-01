"""Bounded HTTP interface for a verified warehouse and model registry."""

import logging
import time
from contextlib import asynccontextmanager
from secrets import compare_digest

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import briefs, data, models, perspectives, prices
from .contracts import Envelope
from .runtime import Store

log = logging.getLogger("meridian.api")


def failure(code, headers=None):
    state = {404: "missing", 409: "unsupported", 422: "unsupported", 503: "error"}.get(
        code, "error"
    )
    message = {
        401: "API authentication required",
        404: "Resource unavailable",
        409: "Incompatible comparison or inactive snapshot",
        422: "Invalid or unsupported request",
        413: "Request too large",
        429: "Scenario budget exceeded",
        405: "Method unavailable",
        415: "JSON required",
        503: "Verified snapshot or registry unavailable",
    }.get(code, "Service request failed")
    return JSONResponse(
        {
            "schema_version": 1,
            "status": state,
            "data": None,
            "warnings": [message],
            "snapshot_id": None,
        },
        status_code=code,
        headers=headers,
    )


def validate_query(request: Request):
    route = request.scope["route"]
    allowed = {p.alias for p in route.dependant.query_params}
    for key in request.query_params:
        if key not in allowed or (
            key != "countries" and len(request.query_params.getlist(key)) != 1
        ):
            raise HTTPException(422, "Unsupported query parameter")


def create_app(*, development=False, store=None, allowed_hosts=(), api_token=None):
    state = store or Store()
    expected_credential = f"Bearer {api_token}".encode("utf-8") if api_token else None

    @asynccontextmanager
    async def lifespan(app):
        try:
            state.current()
        except HTTPException:
            log.error("startup_snapshot_unavailable")
        yield

    app = FastAPI(
        title="MERIDIAN local research",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        debug=False,
        lifespan=lifespan,
        dependencies=[Depends(validate_query)],
    )
    app.state.store = state
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver", *allowed_hosts],
    )
    if development:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
            allow_credentials=False,
        )

    @app.exception_handler(HTTPException)
    async def domain_error(request, exc):
        return failure(exc.status_code, exc.headers)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return failure(422)

    @app.exception_handler(ResponseValidationError)
    async def response_error(request, exc):
        return failure(500)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        start = time.monotonic()
        try:
            if expected_credential is not None:
                credentials = request.headers.getlist("authorization")
                if len(credentials) != 1 or not compare_digest(
                    credentials[0].encode("utf-8"), expected_credential
                ):
                    return failure(401, {"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
            if len(request.scope["query_string"]) > 2048 or len(request.url.path) > 200:
                return failure(413)
            if request.method == "POST":
                if (
                    request.headers.get("content-type", "").split(";")[0]
                    != "application/json"
                ):
                    return failure(415)
                length = request.headers.get("content-length", "")
                if (
                    not length.isdigit()
                    or int(length) > 4096
                    or request.headers.get("transfer-encoding")
                ):
                    return failure(413)
                if len(await request.body()) > 4096:
                    return failure(413)
            elif (
                request.headers.get("transfer-encoding")
                or request.headers.get("content-length", "0") != "0"
            ):
                return failure(413)
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            if getattr(request.state, "generation_id", None):
                response.headers["X-Meridian-Generation"] = request.state.generation_id
            if state.reload_failed:
                response.headers["X-Meridian-State"] = "stale"
            route = getattr(request.scope.get("route"), "path", "unmatched")
            log.info(
                "route=%s status=%d elapsed_ms=%d",
                route,
                response.status_code,
                (time.monotonic() - start) * 1000,
            )
            return response
        except Exception:  # noqa: BLE001 - the outer HTTP boundary must never echo exception text
            log.error("request_failed")
            return failure(500)

    @app.get("/health")
    def health(request: Request, s: data.DB) -> Envelope[data.Health]:
        return data.health(s, request.app.state.store)

    for router in (
        data.router,
        models.router,
        prices.router,
        briefs.router,
        perspectives.router,
    ):
        app.include_router(
            router,
            prefix="/api/v1",
            responses={
                k: {"model": Envelope[None]} for k in (404, 409, 422, 429, 500, 503)
            },
        )
    return app


app = create_app()
