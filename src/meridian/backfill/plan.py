"""A deterministic, finite inventory. There is no open-ended provider crawl."""

import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from meridian.http import local_setting
from meridian.ingest.contracts import Query, check, identity
from meridian.ingest.registry import Catalogue
from meridian.scope import COUNTRIES


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    archive: date
    start: date
    through: date
    india_start: date
    max_requests: PositiveInt = Field(le=1000)
    max_download_bytes: PositiveInt = Field(le=100_000_000)
    max_archive_bytes: PositiveInt = Field(le=250_000_000)
    source_requests: dict[str, int]
    vintages: dict
    manual: dict[str, str]


@dataclass(frozen=True)
class Job:
    query: Query
    sid: str
    kind: str
    pilot: bool = False

    @property
    def key(self):
        return identity("03-v1", self.query.model_dump(), self.sid, self.kind)


def load():
    cfg = Limits.model_validate(yaml.safe_load(Path("config/backfill.yaml").read_text(encoding="utf8")))
    check(cfg.version == 1 and date(2000, 1, 1) <= cfg.start <= cfg.through <= cfg.archive)
    check(cfg.india_start >= date(2012, 1, 1))
    for name in cfg.manual.values():
        check(Path(name).name == name and name.endswith((".csv", ".xlsx")))
    cat = Catalogue()
    cat.historical = True
    # Overrides apply only to this finite campaign. Keep phase 02 fetch bounds unchanged.
    for src, p in list(cat.settings.providers.items()):
        cat.settings.providers[src] = p.model_copy(
            update={
                "max_years": 34,
                "max_bytes": 1_500_000 if src == "oecd" else p.max_bytes,
                "max_pages": 40 if src == "mospi" else p.max_pages,
            }
        )
    return cat, cfg


def inventory(cat, cfg):
    jobs = []

    def add(reg, lo, hi, kind, asof=None, pilot=False):
        code = reg.provider_series_id if reg.source in ("fred", "alfred", "wdi") else reg.indicator
        q = Query(
            source=reg.source,
            country=reg.country_iso3,
            series=code,
            start=lo,
            end=hi,
            limit=500,
            as_of=asof,
        )
        jobs.append(Job(q, reg.series_id, kind, pilot))

    for reg in cat.entries.values():
        source = reg.source
        code = reg.provider_series_id
        lo = cfg.start
        hi = cfg.through
        if source == "wdi":
            add(reg, lo, hi, "annual", pilot=reg.country_iso3 == "IND" and code == "NY.GDP.MKTP.KD.ZG")
        elif source == "imf":
            add(reg, lo, date(cat.settings.weo.horizon, 12, 31), "WEO")
        elif source == "fred":
            if code == "GDPC1":
                add(reg, date(2023, 1, 1), date(2023, 12, 31), "history", pilot=True)
                add(reg, lo, date(2022, 12, 31), "history")
                lo = date(2024, 1, 1)
            while lo <= hi:
                n = {"D": 1, "W": 9}.get(reg.frequency, 30)
                end = min(date(lo.year + n - 1, 12, 31), hi)
                add(reg, lo, end, "history")
                lo = end + timedelta(days=1)
        elif source == "alfred":
            v = cfg.vintages
            if code in v["series"]:
                for cutoff in v["cutoffs"]:
                    add(
                        reg,
                        v["start"],
                        cutoff,
                        "month_end" if cutoff != hi.isoformat() else "latest_cutoff",
                        cutoff,
                    )
            for target, label, cutoff in v["targets"]:
                if code == target:
                    add(reg, label, label, "release_day", cutoff)
        elif source == "oecd":
            add(reg, lo, hi, "CLI")
        elif source == "mospi-release":
            ref = cat.mappings[reg.series_id]["receipt_id"]
            start = {"india_gdp": "2024-04-01", "india_iip": "2025-10-01", "india_nov": "2026-11-01"}[ref]
            add(reg, start, hi, ref, pilot=reg.indicator == "real_gdp")
            if ref == "india_nov":
                add(reg, "2026-01-01", "2026-01-31", "india_cpi")
        elif source == "rbi":
            mapping = cat.mappings[reg.series_id]
            dates = cat.evidence[mapping["receipt_id"]]["coverage"][mapping["receipt_series"]]
            add(reg, min(dates)[:7] + "-01", hi, "manual")
        elif source == "mospi":
            # Calendar year pages, one base and national selection per job.
            start = cfg.india_start
            if reg.indicator == "cpi_legacy_cfpi":
                start = date(2014, 1, 1)
            end = date(2026, 3, 31) if reg.indicator == "iip_legacy_mining" else date(2025, 12, 31)
            while start <= end:
                stop = min(date(start.year, 12, 31), end)
                add(reg, start, stop, "legacy")
                start = stop + timedelta(days=1)
    return sorted(
        jobs, key=lambda j: (not j.pilot, j.query.source, j.query.series, j.query.start, j.query.country)
    )


def periods(reg, q):
    if reg.frequency in ("D", "W"):
        return sum(
            1
            for i in range((q.end - q.start).days + 1)
            if (q.start + timedelta(days=i)).weekday() in (range(5) if reg.frequency == "D" else [2])
        )
    months = (q.end.year - q.start.year) * 12 + q.end.month - q.start.month + 1
    return (months - 1) // {"M": 1, "Q": 3, "A": 12, "fortnightly": 1}[reg.frequency] + 1


def select(cat, jobs, args):
    result = []
    for j in jobs:
        q = j.query
        reg = cat.entries[j.sid]
        if q.country not in COUNTRIES:
            continue
        if args.pilot and not j.pilot:
            continue
        if args.source and q.source != args.source:
            continue
        if args.country and q.country not in args.country.split(","):
            continue
        if args.series and args.series not in (j.sid, q.series, reg.indicator, reg.provider_series_id):
            continue
        start = max(q.start, args.start or q.start)
        end = min(q.end, args.end or q.end)
        if start <= end:
            result.append(
                Job(
                    Query.model_validate({**q.model_dump(), "start": start, "end": end}),
                    j.sid,
                    j.kind,
                    j.pilot,
                )
            )
    check(result, "no approved jobs match filters")
    return result


def describe(cat, cfg, jobs):
    shared = set()
    for job in jobs:
        q = job.query
        r = cat.entries[job.sid]
        m = cat.mappings[job.sid]
        p = cat.settings.providers[q.source]
        estimate = periods(r, q)
        credentials = "public"
        if q.source in ("fred", "alfred"):
            credentials = "FRED_API_KEY " + ("configured" if local_setting("FRED_API_KEY") else "missing")
        elif q.source == "mospi":
            ok = all(local_setting(k) for k in ("MOSPI_USERNAME", "MOSPI_PASSWORD"))
            credentials = "MoSPI login " + ("configured" if ok else "missing")
        elif q.source == "rbi":
            credentials = "reviewed local extract required"
        group = {"wdi": q.series, "oecd": "CLI", "mospi-release": job.kind}.get(q.source, job.key)
        first = group not in shared
        shared.add(group)
        calls = (
            {
                "wdi": 2,
                "imf": 1,
                "oecd": 2,
                "fred": 2,
                "alfred": 3,
                "mospi-release": 1,
                "rbi": 0,
                "mospi": {"cpi_legacy_general": 3, "cpi_legacy_cfpi": 5, "iip_legacy_mining": 4}.get(
                    q.series, 1
                ),
            }[q.source]
            if first
            else 0
        )
        if q.source == "fred":
            if q.series in shared:
                calls = 1
            shared.add(q.series)
        if q.source in ("rbi", "mospi-release"):
            ev = cat.evidence[m["receipt_id"]]
            if job.kind == "india_cpi":
                ev = cat.evidence["india_cpi"]
            estimate = len(ev["coverage"][m["receipt_series"]])
        per_call = {
            "fred": 24000,
            "alfred": 4000,
            "imf": 17000,
            "wdi": 36000,
            "mospi": 2500,
            "oecd": 550000,
            "mospi-release": ev["bytes_read"] if q.source == "mospi-release" else 0,
            "rbi": 0,
        }
        yield {
            "source": q.source,
            "series": q.series,
            "country": q.country,
            "series_id": r.series_id,
            "requested_from": q.start,
            "requested_to": q.end,
            "as_of": q.as_of or "",
            "type": job.kind,
            "frequency": r.frequency,
            "base_year": r.base_year,
            "estimated_observations": estimate,
            "estimated_requests": calls,
            "estimated_bytes": calls * per_call[q.source],
            "shared_request_group": group if group != job.key else "",
            "min_interval_s": p.interval,
            "source_request_cap": cfg.source_requests[q.source],
            "priority": m["priority"],
            "destination": f"data/backfill/{cfg.archive}/runs/{q.source}/",
            "checkpoint": "validated immutable job by hash",
            "dependency": credentials,
            "pilot": job.pilot,
            "job": job.key,
        }


def csv_bytes(rows):
    rows = list(rows)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf8")
