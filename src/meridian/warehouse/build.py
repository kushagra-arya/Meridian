"""Deterministic immutable Parquet snapshots with an atomic current pointer."""

import re
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import check, digest, identity
from meridian.operations.merge import RollingInputs, source_hashes

from . import BUILD, SCHEMA
from .catalog import connect, create_catalog, verify_sql
from .checks import manual
from .derive import derive
from .normalize import normalize
from .quality import evaluate
from .tables import SCHEMAS, validate_table, write_tables

ROOT = Path("data/warehouse")
POINTER = ROOT / "CURRENT.json"


def version_info(inputs):
    code = {}
    package = Path(__file__).resolve().parent.parent
    for path in sorted(package.rglob("*.py")):
        code[path.relative_to(package).as_posix()] = digest(path.read_bytes())
    return {
        "schema_version": SCHEMA,
        "build": BUILD,
        "duckdb": duckdb.__version__,
        "pyarrow": pyarrow.__version__,
        "code_hash": identity(code),
        "input_hash": identity(inputs),
    }


def manifest_id(info):
    return identity(info)


def resolve():
    pointer = read(POINTER)
    sid = pointer["snapshot_id"]
    check(re.fullmatch("[0-9a-f]{64}", sid))
    folder = ROOT / "snapshots" / sid
    check(
        digest((folder / "manifest.json").read_bytes()) == pointer["manifest_hash"],
        "manifest digest mismatch",
    )
    meta = read(folder / "manifest.json")
    check(meta["snapshot_id"] == sid == manifest_id(meta["version"]))
    check(
        meta["version"]["schema_version"] == SCHEMA
        and meta["version"]["input_hash"] == identity(meta["inputs"])
    )
    check(
        digest((folder / "meridian.duckdb").read_bytes()) == pointer["catalog_hash"],
        "catalog digest mismatch",
    )
    return folder, meta


def verify_files(folder, meta):
    check(set(meta["tables"]) == set(SCHEMAS))
    for name, record in meta["tables"].items():
        p = folder / (name + ".parquet")
        check(
            p.stat().st_size == record["bytes"] and digest(p.read_bytes()) == record["sha256"],
            f"corrupt canonical file: {name}",
        )
        validate_table(folder, name, record["rows"])


def query_checks(folder, meta):
    with connect(folder) as db:
        counts = {k: v["rows"] for k, v in meta["tables"].items()}
        check(verify_sql(db, counts, meta.get("superseded", 0)) == meta["view_counts"])
        refs = {tuple(x) for x in meta.get("changed_refs", [])}
        check(manual(db, refs) == meta["official_checks"])


def verify():
    folder, meta = resolve()
    verify_files(folder, meta)
    check(
        meta["inputs"]
        == source_hashes(Path(meta["input_root"]), meta.get("refresh_runs", []), meta["as_of"]),
        "source snapshot changed",
    )
    query_checks(folder, meta)
    return folder, meta


def build(*, entries=None, day=None, locked=False, before_commit=None):
    """Replay the active delta chain even for an explicit offline rebuild."""
    with nullcontext() if locked else writer(ROOT):
        if entries is None and POINTER.exists():
            _, active = resolve()
            entries = active.get("refresh_runs", [])
            day = date.fromisoformat(active["as_of"])
        inputs = RollingInputs(entries or [], day)
        as_at = day or date.fromisoformat(inputs.root.name)
        hashes = source_hashes(inputs.root, inputs.entries, as_at)
        info = version_info(hashes)
        sid = manifest_id(info)
        target = ROOT / "snapshots" / sid
        tables = {name: [] for name in SCHEMAS}
        normalize(inputs, tables, as_at)
        derive(tables, inputs.rules, as_at)
        evaluate(tables, inputs.rules, as_at)
        counts = {name: len(rows) for name, rows in tables.items()}
        check(counts["observations"] + counts["quarantine"] == inputs.expected_rows)
        check(not inputs.entries or counts["quarantine"] == 0, "quarantined data in refresh")
        check(counts["observations"] > 0 and inputs.raw_counts.total() > 0)
        prior = target.exists()
        with TemporaryDirectory(dir=ROOT, prefix=".building-") as temp:
            stage = Path(temp) / "snapshot"
            stage.mkdir()
            write_tables(stage, tables)
            del tables
            files = {}
            for name in SCHEMAS:
                path = stage / (name + ".parquet")
                files[name] = {
                    "rows": counts[name],
                    "sha256": digest(path.read_bytes()),
                    "bytes": path.stat().st_size,
                }
            # Exercise every view in a scratch catalogue before publishing anything.
            create_catalog(stage / "meridian.duckdb", stage, as_at)
            with connect(stage) as db:
                views = verify_sql(db, counts, inputs.superseded)
                refs = manual(db, inputs.changed_refs)
            (stage / "meridian.duckdb").rename(Path(temp) / "scratch.duckdb")
            manifest = {
                "snapshot_id": sid,
                "version": info,
                "as_of": as_at.isoformat(),
                "input_root": inputs.root.as_posix(),
                "inputs": hashes,
                "tables": files,
                "view_counts": views,
                "matched_raw": dict(inputs.raw_counts),
                "official_checks": refs,
                "refresh_runs": inputs.entries,
                "superseded": inputs.superseded,
                "changed_refs": [list(x) for x in sorted(inputs.changed_refs)],
            }
            save(stage / "manifest.json", manifest)
            verify_files(stage, manifest)
            check(
                source_hashes(inputs.root, inputs.entries, as_at) == hashes,
                "archive changed during build",
            )
            if prior:
                check(
                    read(target / "manifest.json") == manifest, "rebuild differs from immutable snapshot"
                )
                verify_files(target, manifest)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                stage.rename(target)
            # Absolute paths bind the local, disposable catalogue to this snapshot.
            db_path = target / "meridian.duckdb"
            if not prior or not db_path.is_file():
                db = Path(temp) / "final.duckdb"
                create_catalog(db, target, as_at)
                db.replace(db_path)
            query_checks(target, manifest)
            if before_commit:
                before_commit(target, manifest)
            save(
                POINTER,
                {
                    "snapshot_id": sid,
                    "manifest_hash": digest((target / "manifest.json").read_bytes()),
                    "catalog_hash": digest(db_path.read_bytes()),
                },
            )
        return target, manifest, prior
