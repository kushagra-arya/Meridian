"""Verified base plus accepted, immutable refresh bundles. Replay without network access."""

from pathlib import Path

from meridian.ingest.contracts import check, digest, identity
from meridian.ingest.storage import inspect_run
from meridian.warehouse.archive import Inputs, fingerprint, reconcile_raw
from meridian.warehouse.normalize import classify, economic_error, exact, registered

HOME = Path("data/operations")


def bundle_path(entry):
    folder = Path(entry["path"])
    check(
        not folder.is_absolute() and folder.resolve().is_relative_to((HOME / "runs").resolve()),
        "untrusted operational input",
    )
    check(
        digest((folder / "manifest.json").read_bytes()) == entry["sha256"], "changed operational manifest"
    )
    return folder


def source_hashes(root, entries, as_of):
    hashes = fingerprint(root)
    if entries:
        # Hash the ordered replay log, including each selection and all file digests
        # transitively referenced by its immutable manifest.
        hashes["@operational"] = identity(entries, str(as_of))
        for entry in entries:
            folder = bundle_path(entry)
            m, _, _ = inspect_run(folder)
            check(m.run_id == folder.name and m.state == "success" and not m.truncated)
    return hashes


def signature(value, status, native, metadata):
    return value, status, native, metadata


def observed_signature(o):
    return signature(
        None if o.status == "missing" else exact(o.value_native),
        o.status,
        o.status_native,
        o.metadata_version,
    )


def validate_economics(reg, rows, catalogue, day):
    registered(reg, catalogue.entries[reg.series_id])
    for row in rows:
        num = observed_signature(row)[0]
        check(not economic_error(row, reg, catalogue.mappings[reg.series_id], num), "invalid observation")
        classify(row, reg, day)
        check(
            row.status != "unknown" and (reg.source == "imf" or row.period_start <= day),
            "unknown status or future observation",
        )


def changes(rows, prior):
    delta = []
    for row in rows:
        previous = prior.get(row.slot)
        incoming = observed_signature(row)
        if previous == incoming:
            continue
        if previous is not None:
            # A withdrawal requires review. Do not replace a valid historical
            # value with a transient API missing marker.
            check(previous[0] is None or incoming[0] is not None, "unreviewed withdrawal")
            check(previous[3] == incoming[3], "metadata changed within release")
        delta.append(row)
    return delta


def descriptor(result, delta):
    return {
        "path": result.path.as_posix(),
        "sha256": digest((result.path / "manifest.json").read_bytes()),
        "selected": [o.version for o in delta],
    }


def add_receipts(tables, folder, m):
    tables["ingestion_runs"].append(
        {
            "run_id": m.run_id,
            "source": m.query.source,
            "series_id": m.series_id,
            "state": m.state,
            "selected": True,
            "started_at": m.started_at,
            "completed_at": m.completed_at,
            "requested_start": m.query.start,
            "requested_end": m.query.end,
            "as_of": m.query.as_of,
            "records": m.records,
            "manifest_path": folder.as_posix() + "/manifest.json",
            "manifest_hash": digest((folder / "manifest.json").read_bytes()),
            "schema_version": m.schema_version,
            "error_code": None,
            "payload_count": len(m.retrievals),
        }
    )
    for i, t in enumerate(m.retrievals):
        tables["retrievals"].append(
            dict(
                run_id=m.run_id, ordinal=i, **t.model_dump(exclude={"source", "schema_version", "media"})
            )
        )


class RollingInputs(Inputs):
    def __init__(self, entries, day):
        super().__init__()
        self.entries = entries
        self.day = day
        self.superseded = 0
        self.changed_refs = set()

    def load(self, tables):
        groups = list(super().load(tables))
        slots = {}
        for m, reg, rows in groups:
            for o in rows:
                check(o.slot not in slots)
                slots[o.slot] = m.run_id
        runs = {r["run_id"] for r in tables["ingestion_runs"]}
        for entry in self.entries:
            folder = bundle_path(entry)
            m, reg, rows = inspect_run(folder)
            check(
                m.state == "success"
                and not m.truncated
                and m.run_id not in runs
                and m.run_id == folder.name
            )
            runs.add(m.run_id)
            validate_economics(reg, rows, self.catalogue, self.day)
            self.raw_counts[reg.source] += reconcile_raw(folder, m, reg, rows)
            selected = set(entry["selected"])
            delta = [o for o in rows if o.version in selected]
            check(len(delta) == len(selected) > 0, "invalid delta selection")
            add_receipts(tables, folder, m)
            self.superseded += len(rows) - len(delta)
            for row in delta:
                if row.slot in slots:
                    self.superseded += 1
                    self.changed_refs.add((reg.series_id, str(row.period_start)))
                slots[row.slot] = m.run_id
            groups.append((m, reg, delta))
        self.expected_rows = len(slots)
        for m, reg, rows in groups:
            kept = [o for o in rows if slots[o.slot] == m.run_id]
            if kept:
                yield m, reg, kept
