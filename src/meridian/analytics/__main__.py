"""Native command-line examples for the Python analytics package."""

import argparse
import json
from dataclasses import asdict

from .research import Research


def main():
    parser = argparse.ArgumentParser(description="MERIDIAN offline analytics")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="verify local inputs and regenerate the research note")
    series = commands.add_parser("series")
    series.add_argument("country")
    series.add_argument("series")
    series.add_argument("--frequency")
    series.add_argument("--start")
    series.add_argument("--end")
    series.add_argument("--transformation")
    series.add_argument("--as-of")
    series.add_argument("--snapshot-id")
    series.add_argument("--limit", type=int, default=50)
    series.add_argument("--offset", type=int, default=0)
    options = vars(parser.parse_args())
    command = options.pop("command")
    if command == "validate":
        from .validation import validate

        print(validate())
    else:
        try:
            result = Research().series(**options)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(asdict(result), default=str, indent=2))


if __name__ == "__main__":
    main()
