"""Explicit offline migration between trusted local MERIDIAN workspaces. No upload client."""

import json
import re
import shutil
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import check, digest
from meridian.warehouse import build as wh
from meridian.warehouse.catalog import create_catalog

PARTS = ("backfill", "manual", "ingest", "operations", "point_in_time", "warehouse")
MAX_BYTES = 512 * 1024 * 1024
MAX_FILES = 40000


def name_ok(name):
    parts = name.split("/")
    check(
        parts[0] in PARTS
        and len(parts) > 1
        and all(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]*", p) and not p.endswith(".") for p in parts),
        "invalid package member",
    )
    check(Path(name).suffix in {".json", ".jsonl", ".bin", ".parquet", ".csv", ".xlsx"})
    check(
        not any(
            p.upper().split(".")[0] in {"CON", "AUX", "PRN", "NUL"}
            or re.fullmatch(r"(COM|LPT)\d+", p, re.IGNORECASE)
            for p in parts
        )
    )


def export_state(path):
    base = Path("data").resolve()
    check(
        base == Path.cwd().resolve() / "data"
        and path.suffix == ".zip"
        and path.resolve().parent == base / "exports"
        and not path.exists()
    )
    with writer(wh.ROOT):
        _, meta = wh.verify()
        path.parent.mkdir(exist_ok=True)
        members = {}
        total = 0
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / "state.zip"
            with ZipFile(staged, "x", compression=ZIP_DEFLATED, compresslevel=4) as pack:
                for part in PARTS:
                    for file in sorted((base / part).rglob("*")):
                        if not file.is_file() or file.name == "writer.lock" or file.suffix == ".duckdb":
                            continue
                        name = file.relative_to(base).as_posix()
                        if (
                            name.startswith("warehouse/examples/")
                            or name.startswith("warehouse/snapshots/")
                            and file.suffix not in (".json", ".parquet")
                        ):
                            continue
                        if any(p.startswith(".") for p in name.split("/")):
                            continue
                        check(not file.is_symlink() and file.resolve().is_relative_to(base))
                        name_ok(name)
                        total += file.stat().st_size
                        check(total <= MAX_BYTES and len(members) < MAX_FILES)
                        content = file.read_bytes()
                        members[name] = digest(content)
                        pack.writestr(name, content)
                pack.writestr(
                    "inventory.json",
                    json.dumps({"version": 1, "snapshot": meta["snapshot_id"], "members": members}),
                )
            checksum = digest(staged.read_bytes())
            staged.rename(path)
    return {
        "mode": "local_export",
        "snapshot": meta["snapshot_id"],
        "sha256": checksum,
        "files": len(members),
    }


def unpack(package, expected, destination):
    check(
        expected
        and re.fullmatch("[0-9a-f]{64}", expected)
        and package.stat().st_size <= MAX_BYTES
        and digest(package.read_bytes()) == expected,
        "supply the trusted export digest",
    )
    with ZipFile(package) as pack:
        names = pack.namelist()
        check(len({n.casefold() for n in names}) == len(names) <= MAX_FILES + 1)
        check(sum(x.file_size for x in pack.infolist()) <= MAX_BYTES + 8_000_000)
        manifest = json.loads(pack.read("inventory.json"))
        check(manifest["version"] == 1 and set(names) == {"inventory.json", *manifest["members"]})
        for name, checksum in manifest["members"].items():
            name_ok(name)
            file = destination / name
            check(file.resolve().is_relative_to(destination.resolve()))
            content = pack.read(name)
            check(digest(content) == checksum)
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as out:
                out.write(content)
    check(read(destination / "warehouse/CURRENT.json")["snapshot_id"] == manifest["snapshot"])
    return manifest


def restore(path, checksum):
    """Only a fresh checkout. Stage new roots and expose the verified pointer last."""
    base = Path("data").resolve()
    check(base == Path.cwd().resolve() / "data" and base.is_dir())
    check(shutil.disk_usage(base).free > MAX_BYTES * 2)
    with writer(base), TemporaryDirectory(dir=base) as tmp:
        stage = Path(tmp).resolve()
        check(stage.parent == base)
        check(not any((base / part).exists() for part in PARTS), "refuse to overlay local state")
        manifest = unpack(path, checksum, stage)
        active = stage / "warehouse/CURRENT.json"
        pointer = read(active)
        sid = pointer["snapshot_id"]
        check(re.fullmatch("[a-f0-9]{64}", sid))
        active.rename(stage / "pending.json")
        moved = []
        try:
            for part in PARTS:
                src = stage / part
                dest = base / part
                if src.exists():
                    check(
                        src.resolve().parent == stage
                        and dest.resolve().parent == base
                        and not dest.exists()
                    )
                    src.rename(dest)
                    moved.append(part)
            for folder in wh.ROOT.joinpath("snapshots").iterdir():
                check(folder.is_dir() and re.fullmatch("[a-f0-9]{64}", folder.name))
                meta = read(folder / "manifest.json")
                check(meta["snapshot_id"] == folder.name == wh.manifest_id(meta["version"]))
                wh.verify_files(folder, meta)
                create_catalog(folder / "meridian.duckdb", folder, date.fromisoformat(meta["as_of"]))
                wh.query_checks(folder, meta)
            current = wh.ROOT / "snapshots" / sid
            check(digest((current / "manifest.json").read_bytes()) == pointer["manifest_hash"])
            meta = read(current / "manifest.json")
            check(Path(meta["input_root"]).resolve().is_relative_to(base / "backfill"))
            check(
                wh.source_hashes(Path(meta["input_root"]), meta.get("refresh_runs", []), meta["as_of"])
                == meta["inputs"]
            )
            pointer["catalog_hash"] = digest((current / "meridian.duckdb").read_bytes())
            save(wh.POINTER, pointer)
        except BaseException:
            for part in reversed(moved):
                check((base / part).resolve().parent == base and (stage / part).resolve().parent == stage)
                (base / part).rename(stage / part)
            raise
    return {"mode": "local_restore", "snapshot": sid, "files": len(manifest["members"])}


def transfer(args):
    if args.export_state:
        result = export_state(args.export_state)
    else:
        result = restore(args.import_state, args.sha256)
    print(json.dumps(result))
    return 0
