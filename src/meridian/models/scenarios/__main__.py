"""Run local reviewed scenarios. Inputs never contain coefficients."""

import argparse
import json
from pathlib import Path

from meridian.backfill.archive import atomic, read

from .contracts import Spec
from .engine import Engine
from .report import csv_bytes, export_rows, write


def main():
    parser = argparse.ArgumentParser(description="MERIDIAN conditional GDP research")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("evaluate")
    run = sub.add_parser("run")
    choice = run.add_mutually_exclusive_group(required=True)
    choice.add_argument("--example")
    choice.add_argument("--spec", type=Path)
    run.add_argument("--export", action="store_true")
    args = parser.parse_args()
    try:
        engine = Engine()
        if args.cmd == "status":
            result = engine.status()
        elif args.cmd == "evaluate":
            result = write(engine)
        else:
            if args.spec:
                if not args.spec.is_file() or args.spec.stat().st_size > 8192:
                    parser.error("expected a single JSON file up to 8192 bytes")
                spec = Spec.model_validate(read(args.spec))
            else:
                spec = next((s for s in engine.examples() if s.name == args.example), None)
                if spec is None:
                    parser.error("unrecognized example")
            record = engine.run(spec)
            result = record.model_dump(mode="json")
            if args.export:
                path = engine.root / "exports" / record.run_id
                atomic(path / "input.json", spec.model_dump_json(indent=2).encode())
                atomic(path / "output.json", record.model_dump_json(indent=2).encode())
                atomic(path / "paths.csv", csv_bytes(export_rows(spec, record)))
        print(json.dumps(result, indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
