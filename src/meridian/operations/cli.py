"""Local-only maintenance entry point. Emit codes, never exception bodies."""

import json
from datetime import date
from pathlib import Path

from meridian.backfill.archive import writer
from meridian.warehouse import build as warehouse

from .service import perform


def register(actions):
    parser = actions.add_parser("refresh", help="bounded local incremental refresh and readiness checks")
    parser.add_argument(
        "--source", choices=("fred", "alfred", "wdi", "imf", "oecd", "mospi", "mospi-release", "rbi")
    )
    parser.add_argument("--country")
    parser.add_argument("--series")
    parser.add_argument("--from", dest="start", type=date.fromisoformat)
    parser.add_argument("--to", dest="end", type=date.fromisoformat)
    parser.add_argument("--file", type=Path)
    for flag in ("dry-run", "retry-failed", "verbose"):
        parser.add_argument("--" + flag, action="store_true")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--gate", action="store_true")
    actions.add_argument("--export-state", type=Path)
    actions.add_argument("--import-state", type=Path)
    parser.add_argument("--sha256")


def command(args):
    try:
        if args.export_state or args.import_state or args.gate:
            if any(
                (
                    args.dry_run,
                    args.source,
                    args.country,
                    args.series,
                    args.file,
                    args.retry_failed,
                    args.start,
                    args.end,
                )
            ):
                raise ValueError("incompatible arguments")
            if args.export_state or args.import_state:
                from .transfer import transfer

                return transfer(args)
            from .gate import generate

            with writer(warehouse.ROOT):
                return generate()
        if args.dry_run:
            return perform(args)
        with writer(warehouse.ROOT):
            return perform(args)
    except Exception as error:  # noqa: BLE001 - safety boundary around external inputs
        print(
            json.dumps(
                {
                    "status": "critical",
                    "exit_code": 2,
                    "reason": type(error).__name__,
                    "action": "Check writer lock, free disk, local archive, credentials, checksums and selection.",
                }
            )
        )
        return 2
