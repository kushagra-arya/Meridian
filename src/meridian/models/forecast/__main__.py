"""CLI for full approved studies or a single named monthly target and horizon."""

import argparse
import json

from .contracts import TARGETS, Disabled
from .engine import CATEGORIES, ROOT, Engine, load
from .report import write_evaluation, write_outlook


def main():
    parser = argparse.ArgumentParser(description="MERIDIAN monthly research")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for command in ("backtest", "train", "forecast"):
        p = cmds.add_parser(command)
        p.add_argument("--target", choices=TARGETS)
        p.add_argument("--horizon", type=int, choices=(1, 3, 6))
        p.add_argument("--changed-only", action="store_true")
    inspect = cmds.add_parser("inspect")
    inspect.add_argument("--kind", choices=CATEGORIES)
    inspect.add_argument("--id")
    inspect.add_argument("--target", choices=TARGETS)
    options = parser.parse_args()
    try:
        if options.cmd == "inspect":
            if bool(options.kind) != bool(options.id):
                parser.error("Supply --kind and --id together")
            if options.id:
                print(load(ROOT, options.kind, options.id).model_dump_json(indent=2))
                return
            inventory = {}
            for kind, (_, id_field) in CATEGORIES.items():
                items = []
                for path in sorted((ROOT / kind).glob("*.json")):
                    r = load(ROOT, kind, path.stem)
                    name = r.registry.name if kind == "studies" else r.name
                    if options.target and name != options.target:
                        continue
                    items.append(
                        {
                            "name": name,
                            "h": r.horizon,
                            "id": getattr(r, id_field),
                            "recorded": r.timestamp if kind == "issues" else r.created_at,
                        }
                    )
                inventory[kind] = items
            print(json.dumps(inventory, default=str, indent=2))
            return
        e = Engine()
        targets = (options.target,) if options.target else TARGETS
        horizons = (options.horizon,) if options.horizon else tuple(e.cfg["horizons"])
        output = []
        studies = []
        sequences = []
        unchanged = 0
        for name in targets:
            selected = []
            for h in horizons:
                try:
                    if options.changed_only and not e.changed(name, h, options.cmd):
                        unchanged += 1
                        continue
                    if options.cmd == "forecast":
                        selected.append(h)
                    elif options.cmd == "backtest":
                        s = e.backtest(name, h)
                        studies.append(s)
                        output.append(
                            {
                                "target": name,
                                "horizon": h,
                                "champion": s.champion,
                                "test": s.results[s.champion].model_dump(),
                                "study_id": s.study_id,
                            }
                        )
                    elif options.cmd == "train":
                        r = e.train(name, h)
                        output.append(
                            {
                                "target": name,
                                "horizon": h,
                                "model": r.fitted.method,
                                "artifact_id": r.artifact_id,
                                "train_end": r.training_end,
                            }
                        )
                except Disabled as exc:
                    output.append({"target": name, "horizon": h, "withheld": str(exc)})
            if selected:
                seq = e.forecast(name, selected)
                sequences.append(seq)
                output.append(seq.model_dump(mode="json"))
        if not (options.target or options.horizon or options.changed_only):
            if studies:
                write_evaluation(studies)
            if sequences:
                write_outlook(sequences)
        print(json.dumps({"results": output, "unchanged": unchanged}, default=str, indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
