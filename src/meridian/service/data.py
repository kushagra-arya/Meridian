"""Read-only economic routes. Every filter is validated before domain access."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from meridian.analytics.features import Summary
from meridian.analytics.research import Comparison
from meridian.analytics.types import Outlook, Series
from meridian.scope import COUNTRIES, Country

from .contracts import Data, Envelope
from .runtime import (
    Coverage,
    Quality,
    Run,
    Snapshot,
    SourceHealth,
    current,
    page,
    reply,
)

router = APIRouter()
DB = Annotated[Snapshot, Depends(current)]
Provider = Literal["fred", "alfred", "wdi", "imf", "mospi", "mospi-release", "rbi", "oecd"]
Frequency = Literal["M", "Q", "A", "D", "W", "fortnightly"]
Name = Annotated[str, Query(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,99}$")]
Sha = Annotated[str, Query(pattern="^[0-9a-f]{64}$")]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=100000)]
Cutoff = Annotated[str, Query(max_length=40, pattern=r"^\d{4}-\d{2}-\d{2}([T ][0-9:.+Z-]+)?$")]
Year = Annotated[int, Query(ge=1900, le=2200)]


class Health(Data):
    review_day: date
    last_collection: datetime | None
    last_refresh: datetime | None
    registry_id: str | None
    model_snapshot: str | None
    models: int
    issued: int
    unavailable: list[str]
    degraded: list[str]
    readiness: dict[str, str]


class CountryInfo(Data):
    iso3: str
    series: int


class Revision(Data):
    event_id: str
    series_id: str
    period_start: date
    change_observed_at: str
    known_by: str
    precision: str
    published_at: str | None
    kind: str
    before_value: Decimal | None
    after_value: Decimal | None
    before_release: str | None
    after_release: str | None
    basis: str


def health(s, store):
    reg = s.registry
    good = reg and reg.snapshot_id == s.sid
    readiness = {
        "nowcasts": "experimental"
        if good and any(r.kind == "retrospective_nowcast" for r in reg.predictions)
        else "missing",
        "forecasts": "partial"
        if good and any(r.kind == "monthly_issue" for r in reg.predictions)
        else "missing",
        "regimes": "partial" if s.regimes else "missing",
        "breaks": "ready" if s.breaks else "missing",
        "decomposition": "partial" if s.cpi else "missing",
        "scenarios": "experimental" if good and reg.scenario else "unsupported",
    }
    problems = list(s.errors)
    if store.reload_failed:
        problems.append("last_good_snapshot_after_failed_reload")
    degraded = [x.provider for x in s.sources if x.status != "ready"]
    status = (
        "stale"
        if store.reload_failed or (reg and not good)
        else "partial"
        if problems or degraded
        else "ready"
    )
    return reply(
        s,
        Health(
            review_day=s.day,
            last_collection=s.last_collection,
            last_refresh=s.last_refresh,
            registry_id=s.registry_id,
            model_snapshot=reg.snapshot_id if reg else None,
            models=sum(m.active for m in reg.models.values()) if reg else 0,
            issued=sum(r.status != "stale" for r in reg.predictions) if reg else 0,
            unavailable=problems,
            degraded=degraded,
            readiness=readiness,
        ),
        status,
        problems,
    )


@router.get("/status")
def status(s: DB, request: Request) -> Envelope[Health]:
    return health(s, request.app.state.store)


@router.get("/countries")
def countries(s: DB) -> Envelope[list[CountryInfo]]:
    return reply(s, [CountryInfo(iso3=c, series=len(s.db.catalogue(c))) for c in COUNTRIES])


@router.get("/indicators")
def indicators(
    s: DB,
    country: Country | None = None,
    source: Provider | None = None,
    frequency: Frequency | None = None,
) -> Envelope[list[str]]:
    names = sorted(
        {
            d.indicator
            for d in s.db.catalogue(country)
            if (not source or d.source == source) and (not frequency or d.frequency == frequency)
        }
    )
    return reply(s, names, "ready" if names else "missing")


@router.get("/series")
def series(
    s: DB,
    country: Country | None = None,
    source: Provider | None = None,
    indicator: Name | None = None,
    frequency: Frequency | None = None,
    series_id: Name | None = None,
    freshness: Literal["stale", "snapshot_only", "within_window", "no_valid_reading"] | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[Coverage]]:
    if start and end and end < start:
        raise HTTPException(422, "Reversed range")
    matches = []
    for sid, c in s.coverage.items():
        d = c.definition
        if all(
            (
                not country or d.country_iso3 == country,
                not source or d.source == source,
                not frequency or frequency == d.frequency,
                not indicator or d.indicator == indicator,
                not series_id or sid == series_id,
                not freshness or c.freshness == freshness,
                not start or (c.end and c.end >= start),
                not end or (c.start and c.start <= end),
            )
        ):
            matches.append(c)
    return page(s, matches, offset, limit, "stale" if freshness == "stale" else "ready")


@router.get("/observations")
def observations(
    s: DB,
    country: Country,
    series_id: Name,
    frequency: Frequency | None = None,
    start: date | None = None,
    end: date | None = None,
    as_of: Cutoff | None = None,
    transformation: Literal["native", "yoy", "qoq", "mom", "change_pp", "monthly_mean"] | None = None,
    snapshot_id: Sha | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[Series]:
    if snapshot_id and snapshot_id != s.sid:
        raise HTTPException(409, "Requested snapshot is not active")
    if series_id not in s.coverage:
        raise HTTPException(404, "Unknown series")
    if s.coverage[series_id].definition.country_iso3 != country:
        raise HTTPException(422, "Country and series do not match")
    data = s.db.series(
        country,
        series_id,
        frequency=frequency,
        start=start,
        end=end,
        transformation=transformation,
        as_of=as_of,
        limit=limit,
        offset=offset,
    )
    ctx = data.context
    state = (
        "missing"
        if not data.rows or not ctx.latest_valid
        else "stale"
        if ctx.freshness == "stale"
        else ("partial" if any(not r.usable for r in data.rows) else "ready")
    )
    return reply(s, data, state, ctx.warnings, data.total, data.next_offset)


@router.get("/overview")
def overview(s: DB, country: Country, as_of: Cutoff | None = None) -> Envelope[dict[str, Summary]]:
    results = s.db.overview(country, as_of=as_of)
    n = sum(bool(r.context.latest_valid) for r in results.values())
    status = (
        "missing"
        if n == 0
        else "partial"
        if n < len(results) or any(r.context.freshness == "stale" for r in results.values())
        else "ready"
    )
    return reply(s, results, status)


@router.get("/comparisons")
def comparisons(
    s: DB,
    indicator: Name,
    year: Year,
    countries: Annotated[list[Country] | None, Query(max_length=len(COUNTRIES))] = None,
    source: Literal["wdi", "imf"] | None = None,
    as_of: Cutoff | None = None,
    require_comparable: bool = False,
) -> Envelope[Comparison]:
    data = s.db.compare(indicator, year, countries=countries, source=source, as_of=as_of)
    compatible = len(data.panels) == 1 and data.panels[0].rankable
    if require_comparable and not compatible:
        raise HTTPException(409, "Definitions or reporting calendars do not support one ranking")
    return reply(
        s,
        data,
        "missing"
        if not data.sample_count
        else "partial"
        if data.missing_countries or not compatible
        else "ready",
        [p.caveat for p in data.panels],
    )


@router.get("/outlooks")
def outlooks(
    s: DB,
    country: Country,
    indicator: Name,
    start_year: Year = 2000,
    end_year: Year = 2035,
    edition: Annotated[str, Query(max_length=80, pattern=r"^[A-Za-z0-9.:@+_-]+$")] | None = None,
    as_of: Cutoff | None = None,
) -> Envelope[Outlook]:
    if end_year - start_year > 99:
        raise HTTPException(422, "Outlook range exceeds 100 years")
    data = s.db.outlook(
        country, indicator, start_year=start_year, end_year=end_year, edition=edition, as_of=as_of
    )
    return reply(s, data, "ready" if data.rows else "missing", data.warnings)


@router.get("/revisions")
def revisions(
    s: DB, series_id: Name, as_of: Cutoff | None = None, limit: Limit = 50, offset: Offset = 0
) -> Envelope[list[Revision]]:
    if series_id not in s.coverage:
        raise HTTPException(404, "Unknown series")
    if series_id not in s.pit.by_series:
        return reply(s, [], "unsupported", ["Native warehouse series only."])
    changes = []
    for row in s.pit.revisions(series_id, cutoff=as_of):
        before = row.pop("before")
        after = row.pop("after")
        changes.append(
            Revision(
                **row,
                before_value=before["value"],
                after_value=after["value"],
                before_release=before["source_release_id"],
                after_release=after["source_release_id"],
                basis=after["availability_basis"],
            )
        )
    return page(
        s, changes, offset, limit, warnings=["Only differences between archived cuts are observable."]
    )


@router.get("/sources")
def sources(s: DB) -> Envelope[list[SourceHealth]]:
    return reply(s, s.sources, "partial" if any(v.status != "ready" for v in s.sources) else "ready")


@router.get("/quality")
def quality(
    s: DB,
    source: Provider | None = None,
    country: Country | None = None,
    series_id: Name | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[Quality]]:
    rows = [
        q
        for q in s.quality
        if (not source or q.source == source)
        and (not country or q.country_iso3 == country)
        and (not series_id or q.series_id == series_id)
    ]
    return page(
        s, rows, offset, limit, "partial" if any(r.severity == "warning" for r in rows) else "ready"
    )


@router.get("/runs")
def runs(
    s: DB,
    kind: Literal["refresh", "collection"] | None = None,
    source: Provider | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Envelope[list[Run]]:
    return page(
        s,
        [r for r in s.runs if (not kind or r.kind == kind) and (not source or source == r.source)],
        offset,
        limit,
    )
