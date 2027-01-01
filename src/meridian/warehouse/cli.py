"""Only predefined reads. Live validation is separate from building and verifying."""

import json
from pathlib import Path

from meridian.backfill.archive import save

from .build import build, resolve, verify, verify_files
from .catalog import EXAMPLES, connect
from .checks import live
from .reports import publish_reports, records


def command(args):
    if args.operation == "build":
        folder, meta, prior = build()
        summary = publish_reports(folder, meta)
        proof = {
            "snapshot_id": meta["snapshot_id"],
            "matched_existing_snapshot": prior,
            "tables": meta["tables"],
            "views": meta["view_counts"],
            "reopened": True,
        }
        save(Path("reports/04_rebuild.json"), proof)
        result = {
            "path": folder,
            "snapshot_id": meta["snapshot_id"],
            "matched_existing_snapshot": prior,
            "tables": summary["tables"],
            "views": summary["views"],
        }
    elif args.operation == "verify":
        folder, meta = verify()
        result = {"validation": "passed", "snapshot_id": meta["snapshot_id"], "path": folder}
    else:
        folder, meta = resolve()
        verify_files(folder, meta)
        with connect(folder) as db:
            if args.operation == "spot-check":
                result = live(db, meta["snapshot_id"])
                print(json.dumps(result))
                return int(not result["matched"])
            if args.name not in EXAMPLES:
                print("Choose a named query: " + ", ".join(EXAMPLES))
                return 2
            result = records(db, EXAMPLES[args.name])
    print(json.dumps(result, default=str))
    return 0
