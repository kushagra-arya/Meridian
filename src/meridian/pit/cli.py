"""Separate CLI entry to preserve the warehouse's immutable source and evidence."""

import argparse
import json

from .access import LANES, Point, open_history
from .audit import audit, verify_audit
from .journal import sync


def main():
    p = argparse.ArgumentParser(prog="python -m meridian.pit")
    p.add_argument(
        "action",
        choices=(
            "audit",
            "verify",
            "sync",
            "latest",
            "as-of",
            "initial-release",
            "revisions",
            "coverage",
            "pseudo",
        ),
    )
    p.add_argument("--series")
    p.add_argument("--cutoff")
    p.add_argument("--lane", choices=sorted(LANES), default="observed")
    p.add_argument("--limit", type=int, default=10)
    args = p.parse_args()
    if args.action in ("as-of", "pseudo") and not args.cutoff:
        p.error("--cutoff required")
    if args.action == "pseudo" and not args.series:
        p.error("--series required")
    if args.cutoff and args.action not in ("as-of", "initial-release", "pseudo", "revisions"):
        p.error("cutoff not supported for this action")
    if args.lane != "observed" and args.action not in ("as-of", "latest"):
        p.error("unsupported lane")
    if not 1 <= args.limit <= 1000:
        p.error("limit must be 1 to 1000")
    if args.action == "audit":
        print(json.dumps(audit()))
        return
    if args.action == "verify":
        print(json.dumps(verify_audit()))
        return
    h = open_history()
    if args.action == "sync":
        print(json.dumps({"created": sync(h)}))
        return
    sid = args.series
    if sid and sid not in h.by_series:
        p.error("unknown native series")
    results = {"mode": args.action, "snapshot": h.meta["snapshot_id"], "cutoff": args.cutoff}
    if args.action == "latest":
        rows = h.latest(sid, lane=args.lane)
    elif args.action == "as-of":
        rows = h.as_of(args.cutoff, sid, lane=args.lane)
    elif args.action == "initial-release":
        rows = h.initial_release(sid, cutoff=args.cutoff)
    elif args.action == "coverage":
        rows = h.coverage_by_vintage(sid)
    elif args.action == "revisions":
        rows = h.revisions(sid, cutoff=args.cutoff)
    else:
        proxy = h.pseudo_real_time(args.cutoff, sid)
        rows = proxy.pop("points")
        results.update(proxy)
    results["total"] = len(rows)
    results["rows"] = [x.evidence() if isinstance(x, Point) else x for x in rows[-args.limit :]]
    print(json.dumps(results, default=str))


if __name__ == "__main__":
    main()
