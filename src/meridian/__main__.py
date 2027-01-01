"""Run at the project root after installing the package."""

from argparse import ArgumentParser

from .audit import run
from .catalogue import CSV, checked, csv_content, validate_receipt
from .ingest import cli


def main():
    parser = ArgumentParser(prog="python -m meridian")
    actions = parser.add_subparsers(dest="action", required=True)
    from .backfill.cli import command, register

    register(actions)
    from .operations.cli import register as register_refresh

    register_refresh(actions)
    warehouse = actions.add_parser("warehouse", help="offline Parquet and DuckDB warehouse")
    warehouse.add_argument("operation", choices=("build", "verify", "query", "spot-check"))
    warehouse.add_argument("name", nargs="?", help="name of an approved example query")
    cli.register(actions)
    actions.add_parser("validate", help="check the reviewed evidence, YAML and CSV offline")
    actions.add_parser("export", help="refresh the CSV from validated YAML")
    audit = actions.add_parser("audit", help="bounded live probes, saved only under data/audit")
    audit.add_argument(
        "--source",
        default="all",
        choices=(
            "all",
            "wdi",
            "imf",
            "mospi",
            "mospi-auth",
            "rbi",
            "oecd",
            "fred",
            "us",
            "releases",
            "history",
        ),
    )
    args = parser.parse_args()
    if args.action == "refresh":
        from .operations.cli import command as refresh

        return refresh(args)
    if args.action == "warehouse":
        from .warehouse.cli import command as warehouse_command

        return warehouse_command(args)
    if args.action == "backfill":
        return command(args)
    if args.action in cli.COMMANDS:
        return cli.command(args)
    if args.action == "audit":
        receipts = run(args.source)
        for receipt in receipts:
            validate_receipt(receipt)
        return int(
            any(
                r["result"] not in {"sample", "document", "metadata", "html", "authenticated"}
                for r in receipts
            )
        )
    rows = checked()
    output = csv_content(rows)
    if args.action == "export":
        CSV.write_text(output, encoding="utf-8", newline="")
    elif CSV.read_text(encoding="utf-8") != output:
        parser.error("CSV differs from validated YAML. Review changes and run export.")
    print(f"{len(rows)} mappings checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
