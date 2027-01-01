"""Native Windows and portable module entry point."""

import argparse
import json

from . import VERSION, Engine, change_between


def main():
    parser = argparse.ArgumentParser(description="MERIDIAN US quarterly real GDP research")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("infer", "train", "timeline"):
        sub = commands.add_parser(name)
        sub.add_argument("economy")
        sub.add_argument("quarter", help="quarter start YYYY-MM-DD")
        if name != "timeline":
            sub.add_argument("--as-of", required=True)
            sub.add_argument("--version", default=VERSION)
    commands.add_parser("backtest")
    diff = commands.add_parser("compare")
    diff.add_argument("earlier")
    diff.add_argument("later")
    args = parser.parse_args()
    try:
        engine = Engine()
        if args.command == "backtest":
            from .report import generate

            result = generate(engine)
        elif args.command == "train":
            design = engine.panel.design(args.economy, args.quarter, args.as_of, args.version)
            key, model = engine.fit(design)
            result = {"artifact_id": key, "model": model.model_dump(mode="json")}
        elif args.command == "infer":
            result = engine.infer(args.economy, args.quarter, args.as_of, args.version).model_dump(
                mode="json"
            )
        elif args.command == "timeline":
            result = [
                {
                    "run_id": r.run_id,
                    "recorded_at": r.recorded_at,
                    "cutoff": r.cutoff,
                    "point": r.point,
                    "model_version": r.model_version,
                    "stage": r.stage,
                }
                for r in engine.timeline(args.economy, args.quarter)
            ]
        else:
            result = change_between(engine.load_run(args.earlier), engine.load_run(args.later))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, default=str, indent=2))


if __name__ == "__main__":
    main()
