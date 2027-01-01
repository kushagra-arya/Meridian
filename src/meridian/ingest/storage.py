"""Immutable local runs. A finished manifest and validated content move into view together."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .contracts import Manifest, Observation, Registry, check, digest, identity


def encode(model):
    return (model.model_dump_json() + "\n").encode()


def inspect_run(folder: Path):
    manifest = Manifest.model_validate_json((folder / "manifest.json").read_bytes())
    check(manifest.schema_version == 1)
    expected = {"registry.json", "observations.jsonl"}
    expected.update(f"raw/{r.raw_payload_id}.bin" for r in manifest.retrievals if r.stored)
    check(set(manifest.checksums) == expected)
    for filename, checksum in manifest.checksums.items():
        check(digest((folder / filename).read_bytes()) == checksum, "file checksum mismatch")
    for r in manifest.retrievals:
        if r.stored:
            filename = f"raw/{r.raw_payload_id}.bin"
            check(r.outcome == "ok" and manifest.checksums[filename] == r.raw_payload_id)
            check((folder / filename).stat().st_size == r.size_bytes)
    reg = Registry.model_validate_json((folder / "registry.json").read_bytes())
    check(
        reg.metadata_version == identity(reg.model_dump(exclude={"metadata_version", "schema_version"}))
    )
    check(
        reg.series_id == manifest.series_id
        and reg.source == manifest.query.source
        and reg.country_iso3 == manifest.query.country
    )
    rows = [
        Observation.model_validate_json(line)
        for line in (folder / "observations.jsonl").read_bytes().splitlines()
    ]
    ids = {r.raw_payload_id for r in manifest.retrievals if r.outcome == "ok"}
    check(len(rows) == manifest.records == len({r.slot for r in rows}) <= manifest.query.limit)
    for row in rows:
        check(
            row.raw_payload_id in ids
            and reg.series_id == row.series_id
            and reg.metadata_version == row.metadata_version
            and row.unit_native == reg.unit_native
            and row.frequency == reg.frequency
        )
        anchor = row.period_end if row.frequency in ("W", "fortnightly") else row.period_start
        check(manifest.query.start <= anchor <= manifest.query.end)
        if reg.source == "alfred":
            check(row.source_release_id == manifest.query.as_of.isoformat())
    return manifest, reg, rows


def validate_path(path):
    folder = path if path.is_dir() else path.parent.parent if path.suffix == ".bin" else path.parent
    manifest, _, _ = inspect_run(folder)
    if path.is_file():
        check(path.name == "manifest.json" or path.relative_to(folder).as_posix() in manifest.checksums)
    else:
        check(path.is_dir())
    return manifest


class Archive:
    def __init__(self, root=Path("data/ingest")):
        self.root = root

    def reconcile(self, reg, rows):
        """Match against the latest local version for each native period and edition."""
        latest = {}
        for path in (self.root / reg.source).glob("*/*/manifest.json"):
            record = Manifest.model_validate_json(path.read_bytes())
            if reg.series_id != record.series_id or record.state != "success":
                continue
            for prior in inspect_run(path.parent)[2]:
                if prior.slot not in latest or prior.retrieved_at > latest[prior.slot].retrieved_at:
                    latest[prior.slot] = prior
        repeats = revisions = 0
        resolved = []
        for row in rows:
            old = latest.get(row.slot)
            if old and old.version == row.version:
                repeats += 1
                changes = {"first_seen_at": old.first_seen_at}
                if row.availability_basis == "local_first_seen":
                    changes["available_at"] = old.first_seen_at.isoformat()
                row = Observation.model_validate({**row.model_dump(), **changes})
            elif old:
                revisions += 1
                row = row.model_copy(
                    update={"quality_flags": row.quality_flags + ("changed_since_last_run",)}
                )
            resolved.append(row)
        return resolved, repeats, revisions

    def before_publish(self, stage):
        """Optional application-specific budget check before atomic publication."""

    def publish(self, record: Manifest, registry: Registry, rows, bodies):
        folder = self.root / registry.source / record.started_at.date().isoformat()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / record.run_id
        # Temporary sibling directories have an extra level and are excluded by reconcile().
        with TemporaryDirectory(dir=folder, prefix=".pending-") as tmp:
            stage = Path(tmp) / "run"
            stage.mkdir()
            files = {"registry.json": encode(registry), "observations.jsonl": b"".join(map(encode, rows))}
            for retrieval in record.retrievals:
                if retrieval.stored:
                    key = retrieval.raw_payload_id
                    files[f"raw/{key}.bin"] = bodies[key]
            for name, body in files.items():
                path = stage / name
                path.parent.mkdir(exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(body)
            checksums = {name: digest(b) for name, b in files.items()}
            final = record.model_copy(update={"checksums": checksums})
            (stage / "manifest.json").write_bytes(encode(final))
            valid, _, _ = inspect_run(stage)
            self.before_publish(stage)
            stage.rename(target)
        return valid, target
