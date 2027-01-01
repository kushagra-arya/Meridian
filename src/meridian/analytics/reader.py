"""Closed, snapshot-pinned read API. No caller-supplied SQL or paths."""

import itertools
import json
from collections import defaultdict
from dataclasses import fields
from datetime import date

from meridian.audit import COUNTRIES as ARCHIVE_COUNTRIES
from meridian.ingest.contracts import check
from meridian.pit.access import Point, bounds, instant
from meridian.scope import COUNTRIES
from meridian.warehouse.build import resolve, verify, verify_files
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .supplements import IDS, india_supplement, us_panel
from .types import Context, Definition, Outlook, Reading, Series

OBSERVATIONS = """SELECT * REPLACE (
    cast(first_seen_at AS VARCHAR) AS first_seen_at,
    cast(retrieved_at AS VARCHAR) AS retrieved_at)
    FROM observations"""
REGISTRY = """SELECT r.*, q.stale_after_days, q.revision_eligibility
    FROM series_registry r JOIN source_quality q USING (series_id)
    ORDER BY series_id, metadata_version"""
TRANSFORMS = {"yoy", "mom", "qoq", "change_pp", "monthly_mean"}
WEO = {"real_gdp_growth", "cpi_inflation", "general_gov_gross_debt", "general_gov_net_lending"}


def day(value):
    if isinstance(value, str):
        check(len(value) == 10, "expected YYYY-MM-DD")
        value = date.fromisoformat(value)
    check(type(value) is date and 1900 <= value.year <= 2200, "invalid period")
    return value


def integer(value, low, high):
    check(type(value) is int and low <= value <= high, "integer outside bounds")


def cutoff(value):
    if value is None:
        return None
    window = bounds(value)
    day(window[1].date())
    return window


def _row(raw, **additions):
    values = {f.name: raw[f.name] for f in fields(Reading) if f.name in raw}
    values["quality_flags"] = tuple(raw["quality_flags"])
    values.update(additions)
    return Reading(**values)


def _context(d, rows, sid, as_of, review):
    latest = next((r for r in reversed(rows) if r.usable), None)
    notes = []
    if d.source == "wdi":
        notes.append("National reporting calendars unverified. Compare WDI year labels only.")
    if d.source == "alfred":
        notes.append("Sampled ALFRED cutoffs only. No interpolation between vintages.")
    if d.supplement_hash and d.source == "mospi":
        notes.append("Separate MoSPI archive. Latest revisions known only from local receipt.")
        if d.series_id.startswith(IDS["cpi"]):
            notes.append("Official linked headline. Basket changes in January 2025.")
    if d.seasonal_adjustment in {"unknown", "NSA"} and d.frequency in {"M", "Q"}:
        notes.append("Seasonality may affect short-period changes.")
    if any("reporting_months_absent" in r.quality_flags for r in rows):
        notes.append("Reporting months absent. Treat as year labels only.")
    if any(r.record_class == "estimate" for r in rows):
        notes.append("Includes provider estimates.")
    if any(r.is_partial for r in rows):
        notes.append("Partial periods excluded from calculations.")
    if any(r.value is None for r in rows):
        notes.append("Explicit missing values retained.")
    if not latest:
        state = "no_valid_reading"
    elif d.stale_after_days is None:
        state = "snapshot_only"
    else:
        state = "stale" if (review - latest.period_end).days > d.stale_after_days else "within_window"
    return Context(
        d,
        sid,
        str(as_of) if as_of is not None else None,
        review,
        rows[-1].period_start if rows else None,
        latest,
        state,
        tuple(notes),
    )


class Reader:
    """Pin the verified active snapshot once. A new instance sees a new publication."""

    def __init__(self, *, snapshot_id=None, verify_archive=False, include_supplement=True, archive=False):
        self.countries = ARCHIVE_COUNTRIES if archive else COUNTRIES
        folder, meta = verify() if verify_archive else resolve()
        self.snapshot_id = meta["snapshot_id"]
        check(snapshot_id is None or snapshot_id == self.snapshot_id, "snapshot mismatch")
        if not verify_archive:
            verify_files(folder, meta)
        self.review_day = day(meta["as_of"])
        self._meta = meta
        self._definitions = {}
        self._raw = defaultdict(list)
        self._derived = defaultdict(list)
        self._supplement = {}
        self._include_supplement = include_supplement
        with connect(folder) as db:
            updates = {}
            excluded = set()
            for row in records(db, REGISTRY):
                if row["country_iso3"] not in self.countries:
                    excluded.add(row["series_id"])
                    continue
                d = Definition(**{f.name: row[f.name] for f in fields(Definition) if f.name in row})
                prior = self._definitions.setdefault(d.series_id, d)
                check(prior.definition_id == d.definition_id, "ambiguous economic definition")
                if d.source in {"fred", "wdi"}:
                    updates[d.series_id, row["metadata_version"]] = row["release_metadata"]
            for r in records(db, OBSERVATIONS):
                if r["series_id"] in excluded:
                    continue
                p = Point(**{k: r[k] for k in Point.__dataclass_fields__})
                check(p.definition_id == self._definitions[p.series_id].definition_id)
                attrs = json.loads(p.attributes_json) if p.source in {"alfred", "imf"} else {}
                note = updates.get((p.series_id, r["metadata_version"]))
                self._raw[p.series_id].append(
                    (
                        p,
                        _row(
                            r,
                            latest_actual_label=attrs.get("latest_actual"),
                            latest_vintage_on_or_before_cutoff=attrs.get(
                                "latest_vintage_on_or_before_cutoff"
                            ),
                            provider_update_note=note,
                        ),
                    )
                )
            for r in records(db, "SELECT * FROM derived_observations"):
                if r["series_id"] in excluded:
                    continue
                check(r["definition_id"] == self._definitions[r["series_id"]].definition_id)
                self._derived[r["series_id"]].append(r)
            self._paths = {
                run: path
                for run, path in db.execute(
                    "SELECT run_id, manifest_path FROM ingestion_runs"
                ).fetchall()
            }
        if include_supplement:
            for d, rows in india_supplement(self.snapshot_id):
                check(d.series_id not in self._definitions, "supplement identity collision")
                self._definitions[d.series_id] = d
                self._supplement[d.series_id] = tuple(rows)

    def catalogue(self, country=None):
        check(country is None or country in self.countries, "unsupported country")
        return tuple(d for d in self._definitions.values() if not country or d.country_iso3 == country)

    def vintage(self, code, as_of, *, transformation="native", start=None, end=None):
        """Exact, separately archived US ALFRED information date. No nearest-date fallback."""
        names = {
            "GDPC1": "real_gdp",
            "PAYEMS": "nonfarm_payrolls",
            "INDPRO": "industrial_production",
            "RSAFS": "retail_food_sales",
        }
        check(self._include_supplement and code in names, "unsupported vintage selection")
        at = day(as_of)
        lo = day(start) if start is not None else date.min
        hi = day(end) if end is not None else date.max
        check(lo <= hi, "reversed period range")
        d, raw = us_panel(
            self.snapshot_id,
            self._definitions["fred.USA." + names[code]],
            code,
            at.isoformat(),
            transformation,
        )
        rows = tuple(r for r in raw if lo <= r.period_start <= hi)
        check(len(rows) <= 500, "narrow the vintage date range")
        return Series(_context(d, rows, self.snapshot_id, at, at), rows, len(rows))

    def _definition(self, country, series, frequency, transformation, snapshot_id):
        check(country in self.countries, "unsupported country")
        check(snapshot_id is None or snapshot_id == self.snapshot_id, "snapshot mismatch")
        check(isinstance(series, str) and series in self._definitions, "unknown series ID")
        if transformation is not None:
            if transformation == "native":
                check(not self._definitions[series].parent_series_id, "expected a native series")
            else:
                check(transformation in TRANSFORMS, "unsupported transformation")
                series += "." + transformation
                check(series in self._definitions, "unregistered transformation for this series")
        d = self._definitions[series]
        check(country == d.country_iso3, "country mismatch")
        check(frequency is None or frequency == d.frequency, "frequency mismatch")
        return d

    def _native(self, sid, window, outlook=False):
        for p, r in self._raw[sid]:
            if window and not p.visible(window):
                continue
            if not outlook:
                if p.source == "imf" and p.record_class not in {"published", "missing"}:
                    continue
                if p.lane == "projections" or (window and p.period_end > window[0]):
                    continue
            yield p, r

    def _observed(self, d, window):
        sid = d.series_id
        if sid in self._supplement:
            return [
                r
                for r in self._supplement[sid]
                if not window or (instant(r.available_at) <= window[1] and r.period_end <= window[0])
            ]
        if not d.parent_series_id:
            selected = {}
            for p, r in self._native(sid, window):
                prev = selected.get(p.period_start)
                if not prev or p.order() > prev[0].order():
                    selected[p.period_start] = (p, r)
            return [selected[k][1] for k in sorted(selected)]

        # Filter parents first. A saved growth rate with a superseded numerator is unsafe.
        parents = {
            r.observation_id: r for r in self._observed(self._definitions[d.parent_series_id], window)
        }
        result = {}
        for raw in self._derived[sid]:
            keys = tuple(raw["parent_ids"])
            if not keys or not all(k in parents for k in keys):
                continue
            start = raw["period_start"]
            if window and raw["period_end"] > window[0]:
                continue
            check(start not in result, "ambiguous derived period")
            last = parents[keys[-1]]
            check(
                all(
                    parents[k].availability_basis == last.availability_basis
                    and parents[k].source_release_id == last.source_release_id
                    for k in keys
                )
            )
            monthly = d.transformation == "monthly_mean"
            result[start] = _row(
                raw,
                record_class="derived",
                parent_ids=keys,
                period_label_native=None if monthly else last.period_label_native,
                availability_basis=last.availability_basis,
                source_published_at=last.source_published_at,
                publication_precision=last.publication_precision,
                metadata_version=raw["definition_id"],
                provider_update_note=last.provider_update_note,
                latest_vintage_on_or_before_cutoff=last.latest_vintage_on_or_before_cutoff,
            )
        return [result[k] for k in sorted(result)]

    def _series(
        self,
        country,
        series,
        *,
        frequency=None,
        start=None,
        end=None,
        transformation=None,
        as_of=None,
        snapshot_id=None,
    ):
        d = self._definition(country, series, frequency, transformation, snapshot_id)
        lo, hi = (
            day(start) if start is not None else date.min,
            day(end) if end is not None else date.max,
        )
        check(lo <= hi, "reversed reference period range")
        window = cutoff(as_of)
        review = window[1].date() if window else self.review_day
        rows = tuple(r for r in self._observed(d, window) if lo <= r.period_start <= hi)
        ctx = _context(d, rows, self.snapshot_id, as_of, review)
        return Series(ctx, rows, len(rows))

    def series(
        self,
        country,
        series,
        *,
        frequency=None,
        start=None,
        end=None,
        transformation=None,
        as_of=None,
        snapshot_id=None,
        limit=500,
        offset=0,
    ):
        """Ascending by period start. Context describes the whole filtered range."""
        integer(limit, 1, 500)
        integer(offset, 0, 1_000_000)
        result = self._series(
            country,
            series,
            frequency=frequency,
            start=start,
            end=end,
            transformation=transformation,
            as_of=as_of,
            snapshot_id=snapshot_id,
        )
        stop = offset + limit
        return Series(
            result.context,
            result.rows[offset:stop],
            result.total,
            offset,
            stop if stop < result.total else None,
        )

    def outlook(self, country, indicator, *, start_year=1900, end_year=2200, as_of=None, edition=None):
        """One WEO edition. The reference year is the native target label, including FY start year."""
        check(indicator in WEO, "expected an annual IMF WEO indicator")
        integer(start_year, 1900, 2200)
        integer(end_year, start_year, 2200)
        d = self._definition(country, f"imf.{country}.{indicator}", "A", "native", None)
        rows = [r for _, r in self._native(d.series_id, cutoff(as_of), outlook=True)]
        releases = {r.source_release_id: instant(r.source_published_at) for r in rows}
        if edition is not None:
            check(edition in releases, "edition unavailable at cutoff")
        elif releases:
            edition = max(releases, key=releases.get)
        selected = sorted(
            (
                r
                for r in rows
                if r.source_release_id == edition
                and start_year <= int(r.period_label_native) <= end_year
            ),
            key=lambda r: r.period_start,
        )
        check(len({r.period_start for r in selected}) == len(selected), "duplicate WEO target")
        notes = [
            "IMF WEO annual outlook. Only projection rows are confirmed IMF projections.",
            "Staff and forward estimates have an unresolved forecast boundary.",
        ]
        if any("reporting_months_absent" in r.quality_flags for r in selected):
            notes.append("Year labels only. Reporting months unavailable.")
        return Outlook(
            d,
            self.snapshot_id,
            str(as_of) if as_of is not None else None,
            edition,
            selected[-1].period_start if selected else None,
            tuple(selected),
            tuple(notes),
        )

    def forecast_history(self, country, indicator, target_year, *, as_of=None):
        """Compare only confirmed forecasts for one unchanged annual definition and target."""
        integer(target_year, 1900, 2200)
        check(indicator in WEO, "expected an annual IMF WEO indicator")
        d = self._definition(country, f"imf.{country}.{indicator}", "A", "native", None)
        editions = sorted(
            {r.source_release_id for _, r in self._native(d.series_id, cutoff(as_of), outlook=True)}
        )
        history = [
            self.outlook(
                country, indicator, start_year=target_year, end_year=target_year, as_of=as_of, edition=e
            )
            for e in editions
        ]
        history = sorted(
            (o for o in history if o.rows), key=lambda o: instant(o.rows[0].source_published_at)
        )
        revisions = forecast_revisions([o.rows[0] for o in history])
        return {
            "definition": d,
            "snapshot_id": self.snapshot_id,
            "target_year": target_year,
            "editions": history,
            "revisions": revisions,
            "reason": None if revisions else "Two compatible confirmed IMF forecasts required",
        }


def forecast_revisions(rows):
    forecasts = [r for r in rows if r.record_class == "projection" and r.value is not None]
    result = []
    for a, b in itertools.pairwise(forecasts):
        check(
            a.source_release_id
            and b.source_release_id
            and a.source_release_id != b.source_release_id
            and instant(a.source_published_at) < instant(b.source_published_at)
            and (a.period_start, a.period_end) == (b.period_start, b.period_end),
            "incompatible WEO editions or targets",
        )
        result.append(
            {"from": a.source_release_id, "to": b.source_release_id, "change_pp": b.value - a.value}
        )
    return result
