"""Strict, date-precision-aware access. No period-end assumption in the strict path."""

import json
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import yaml

from meridian.ingest.contracts import check, identity, shift_month
from meridian.warehouse.build import verify
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

POLICY = Path("config/point_in_time.yaml")
LANES = {"observed", "estimates", "projections"}


def instant(value):
    ts = datetime.fromisoformat(value) if isinstance(value, str) else value
    check(isinstance(ts, datetime) and ts.utcoffset() is not None, "timezone required")
    return ts.astimezone(UTC)


def bounds(cutoff):
    """A bare date includes that information day. An instant excludes same-day date-only evidence."""
    if isinstance(cutoff, str) and len(cutoff) == 10:
        cutoff = date.fromisoformat(cutoff)
    if type(cutoff) is date:
        return cutoff, datetime.combine(cutoff, datetime.max.time(), UTC)
    utc = instant(cutoff)
    return utc.date() - timedelta(days=1), utc


@dataclass(frozen=True, slots=True)
class Point:
    series_id: str
    period_start: date
    period_end: date
    period_label_native: str
    frequency: str
    value: Decimal | None
    canonical_unit: str
    status: str
    record_class: str
    definition_id: str
    available_at: str | None
    availability_precision: str
    availability_basis: str
    source_release_id: str | None
    source_published_at: str | None
    first_seen_at: str
    retrieved_at: str
    observation_id: str
    raw_payload_id: str
    run_id: str
    attributes_json: str = "{}"

    @property
    def source(self):
        return self.series_id.split(".")[0]

    @property
    def lane(self):
        if self.record_class in {"projection", "forward_estimate"} or self.status == "projected":
            return "projections"
        if self.record_class in {"staff_estimate", "estimate"} or self.status == "estimate":
            return "estimates"
        return "observed"

    @property
    def slot(self):
        return self.series_id, self.period_start, self.period_end, self.definition_id

    def knowledge(self):
        if self.availability_basis == "unknown" or not self.available_at:
            return None
        if self.availability_basis == "local_first_seen":
            if self.availability_precision != "timestamp":
                return None
            return max(instant(self.first_seen_at), instant(self.available_at))
        if self.availability_basis == "documented_release":
            if self.available_at != self.source_published_at or not self.source_release_id:
                return None
        elif self.availability_basis == "verified_historical_vintage":
            attrs = json.loads(self.attributes_json)
            if not (
                self.source == "alfred"
                and self.source_release_id == self.available_at
                and attrs.get("realtime_start") == attrs.get("realtime_end") == self.available_at
                and attrs.get("latest_vintage_on_or_before_cutoff")
                and attrs["latest_vintage_on_or_before_cutoff"] <= self.available_at
            ):
                return None
        else:
            return None
        if self.availability_precision == "date":
            return date.fromisoformat(self.available_at)
        if self.availability_precision == "timestamp":
            return instant(self.available_at)
        return None

    def visible(self, window):
        day, stamp = window
        at = self.knowledge()
        if at is None:
            return False
        if self.lane == "observed" and self.period_end > day:
            return False
        return at <= day if type(at) is date else at <= stamp

    def order(self):
        at = self.knowledge()
        if at is None:
            return (date.min, 0, "", self.retrieved_at, self.observation_id)
        # The day is a sorting bucket, not an invented timestamp.
        d = at if type(at) is date else at.date()
        return d, int(type(at) is date), at.isoformat(), self.retrieved_at, self.observation_id

    def evidence(self):
        fields = asdict(self)
        fields["lane"] = self.lane
        return fields


def event(previous, current):
    if previous.slot != current.slot or (previous.value, previous.status) == (
        current.value,
        current.status,
    ):
        return None
    if previous.knowledge() is None or current.knowledge() is None:
        return None
    check(previous.order() <= current.order(), "out-of-order change")
    return {
        "event_id": identity(
            previous.observation_id, current.observation_id, previous.available_at, current.available_at
        ),
        "series_id": current.series_id,
        "period_start": current.period_start,
        "change_observed_at": current.retrieved_at,
        "known_by": current.available_at,
        "precision": current.availability_precision,
        "published_at": current.source_published_at,
        "kind": "edition_update"
        if current.source == "imf"
        else "vintage_difference"
        if current.source == "alfred"
        else "observed_change",
        "before": previous.evidence(),
        "after": current.evidence(),
    }


class History:
    def __init__(self, points, policy, meta=None):
        self.policy = policy
        self.meta = meta
        self.by_series = defaultdict(list)
        seen = set()
        for p in points:
            token = (p.slot, p.available_at, p.value, p.status, p.source_release_id)
            if token in seen:
                continue
            seen.add(token)
            self.by_series[p.series_id].append(p)
        for group in self.by_series.values():
            group.sort(key=lambda p: (p.period_start, p.order()))
            # Repeated local pulls prove the same vintage. Keep the earliest receipt.
            last = {}
            unique = []
            for p in group:
                prev = last.get(p.slot)
                if (
                    p.availability_basis == "local_first_seen"
                    and prev
                    and prev.availability_basis == "local_first_seen"
                    and (prev.value, prev.status) == (p.value, p.status)
                    and prev.knowledge() is not None
                ):
                    continue
                last[p.slot] = p
                unique.append(p)
            group[:] = unique

    def rows(self, series_id=None):
        if series_id is not None:
            return iter(self.by_series.get(series_id, ()))
        return (p for group in self.by_series.values() for p in group)

    def _select(self, series_id, lane, window=None, missing=False):
        check(lane in LANES)
        result = {}
        for p in self.rows(series_id):
            if window and not p.visible(window):
                continue
            if p.status == "unknown" or p.record_class == "unknown":
                continue
            if p.lane != lane and p.status != "missing":
                continue
            key = p.slot
            if key not in result or result[key].order() < p.order():
                result[key] = p
        return [p for p in result.values() if p.lane == lane and (p.value is not None or missing)]

    def latest(self, series_id=None, *, lane="observed", missing=False):
        """Latest revision of each period. No historical eligibility claim."""
        return self._select(series_id, lane, missing=missing)

    def through(self, cutoff):
        """Freeze all eligible revisions, without collapsing to a single latest release."""
        window = bounds(cutoff)
        return History((p for p in self.rows() if p.visible(window)), self.policy, self.meta)

    def as_of(self, cutoff, series_id=None, *, lane="observed", missing=False):
        """Last evidenced value per period by cutoff. Gaps between snapshots are not reconstructed."""
        return self._select(series_id, lane, bounds(cutoff), missing)

    def initial_release(self, series_id=None, *, cutoff=None):
        result = []
        for p in self.rows(series_id):
            spec = self.policy["initial"].get(p.series_id)
            if not spec or p.value is None or p.lane != "observed":
                continue
            ref = spec["dates"].get(str(p.period_start))
            if (
                ref
                and ref == p.source_release_id
                and p.knowledge() == date.fromisoformat(ref)
                and json.loads(p.attributes_json).get("latest_vintage_on_or_before_cutoff") == ref
                and (cutoff is None or p.visible(bounds(cutoff)))
            ):
                result.append(replace(p, source_published_at=ref))
        return result

    def revisions(self, series_id=None, *, cutoff=None):
        prior = {}
        changes = []
        window = bounds(cutoff) if cutoff is not None else None
        for p in self.rows(series_id):
            if p.knowledge() is None or (window and not p.visible(window)):
                continue
            last = prior.get(p.slot)
            if last:
                change = event(last, p)
                if change:
                    changes.append(change)
            prior[p.slot] = p
        return changes

    def coverage_by_vintage(self, series_id=None):
        groups = defaultdict(list)
        for p in self.rows(series_id):
            if p.knowledge() is not None:
                groups[p.series_id, p.source_release_id, p.availability_basis, p.lane].append(p)
        result = []
        for (sid, release, basis, lane), rows in sorted(groups.items(), key=lambda x: str(x[0])):
            result.append(
                {
                    "series_id": sid,
                    "release": release,
                    "basis": basis,
                    "lane": lane,
                    "rows": len(rows),
                    "numeric": sum(p.value is not None for p in rows),
                    "periods": len({p.period_start for p in rows}),
                    "start": min(p.period_start for p in rows),
                    "end": max(p.period_end for p in rows),
                    "known_from": min(p.available_at for p in rows),
                    "known_through": max(p.available_at for p in rows),
                }
            )
        return result

    def pseudo_real_time(self, cutoff, series_id):
        """Explicit planning approximation, never a provider-confirmed availability claim."""
        check(
            series_id in self.by_series
            and self.by_series[series_id][0].frequency
            in self.policy["pseudo"].get(self.by_series[series_id][0].source, {}),
            "no approved pseudo policy for this source and frequency",
        )
        day, _ = bounds(cutoff)
        selected = []
        for p in self.latest(series_id):
            wait = self.policy["pseudo"].get(p.source, {}).get(p.frequency)
            if wait is None:
                continue
            # Require complete following calendar month(s).
            if shift_month(p.period_end.replace(day=1), 1 + wait) - timedelta(days=1) <= day:
                selected.append(p)
        return {
            "mode": "PSEUDO_REALTIME",
            "assumption": "Latest revisions with one full month embargo",
            "cutoff": str(cutoff),
            "points": selected,
        }


def snapshot_points(folder):
    with connect(folder) as db:
        fields = list(Point.__dataclass_fields__)
        cols = [
            f"cast({f} as varchar) as {f}" if f in ("retrieved_at", "first_seen_at") else f
            for f in fields
        ]
        return [
            Point(**r)
            for r in records(
                db,
                "SELECT "
                + ",".join(cols)
                + " FROM observations ORDER BY series_id,period_start,retrieved_at",
            )
        ]


def open_history():
    from .journal import previous_points

    folder, meta = verify()
    policy = yaml.safe_load(POLICY.read_text(encoding="utf8"))
    check(policy["version"] == 1 and policy["review_date"] <= meta["as_of"])
    current = snapshot_points(folder)
    extra = previous_points(meta, current)
    return History([*extra, *current], policy, meta)
