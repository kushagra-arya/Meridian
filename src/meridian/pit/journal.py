"""Append-only evidence references and change records. The originals stay immutable."""

import json
from dataclasses import replace
from pathlib import Path

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import check, digest
from meridian.ingest.storage import inspect_run
from meridian.warehouse.build import ROOT as STORE
from meridian.warehouse.build import verify_files
from meridian.warehouse.catalog import connect
from meridian.warehouse.normalize import exact

from .access import snapshot_points

ROOT = Path("data/point_in_time")


def previous_points(meta, current, root=ROOT, store=STORE, ingest=Path("data/ingest")):
    """Include previously registered snapshots and matching first-seen local intake evidence."""
    result = []
    for ref in sorted((root / "snapshots").glob("*.json")):
        if ref.stem == meta["snapshot_id"]:
            continue
        folder = store / "snapshots" / ref.stem
        file = folder / "manifest.json"
        check(digest(file.read_bytes()) == read(ref)["manifest_hash"], "old snapshot changed")
        old = read(file)
        check(old["snapshot_id"] == ref.stem)
        verify_files(folder, old)
        result.extend(snapshot_points(folder))
    with connect(store / "snapshots" / meta["snapshot_id"]) as db:
        definitions = dict(
            db.execute(
                "select metadata_version,definition_id from series_registry where not is_derived"
            ).fetchall()
        )
    # Early Phase 02 checks can demonstrate local knowledge before the main campaign.
    # Accept only schema-checked receipts matching an approved native definition.
    refs = {
        (p.series_id, p.definition_id): p for p in current if p.availability_basis == "local_first_seen"
    }
    for path in sorted(ingest.glob("*/*/*/manifest.json")):
        m, r, rows = inspect_run(path.parent)
        if m.state != "success" or r.metadata_version not in definitions:
            continue
        base = refs.get((r.series_id, definitions[r.metadata_version]))
        if not base:
            continue
        for o in rows:
            if o.availability_basis != "local_first_seen" or o.source_release_id is not None:
                continue
            check(o.source_published_at is None and o.unit_native == r.unit_native)
            check(o.status in ("missing", "published", "provisional", "estimate"))
            result.append(
                replace(
                    base,
                    period_start=o.period_start,
                    period_end=o.period_end,
                    period_label_native=o.period_label_native,
                    value=None if o.status == "missing" else exact(o.value_native),
                    status=o.status,
                    record_class=o.status,
                    available_at=o.available_at,
                    first_seen_at=o.first_seen_at.isoformat(),
                    retrieved_at=o.retrieved_at.isoformat(),
                    run_id=m.run_id,
                    raw_payload_id=o.raw_payload_id,
                    observation_id=o.version,
                    attributes_json=json.dumps(o.attributes, sort_keys=True),
                )
            )
    return sorted(result, key=lambda x: x.retrieved_at)


def sync(history, root=ROOT, store=STORE):
    """A duplicate review creates no new events. Never mutate prior events."""
    created = 0
    with writer(root):
        if history.meta:
            sid = history.meta["snapshot_id"]
            path = store / "snapshots" / sid / "manifest.json"
            entry = {"snapshot_id": sid, "manifest_hash": digest(path.read_bytes())}
            ref = root / "snapshots" / (sid + ".json")
            if ref.exists():
                check(read(ref) == entry, "snapshot reference mismatch")
            else:
                save(ref, entry)
        for change in history.revisions():
            record = json.loads(json.dumps(change, default=str))
            path = root / "changes" / (record["event_id"] + ".json")
            if path.exists():
                check(read(path) == record, "change record mismatch")
                continue
            save(path, record)
            created += 1
    return created
