import argparse
import json

from .report import generate
from .study import Inflation


def main():
    parser = argparse.ArgumentParser(description="Offline national CPI study")
    parser.add_argument("--country", choices=("USA", "IND"))
    parser.add_argument("--period", help="month start YYYY-MM-DD")
    args = parser.parse_args()
    if bool(args.country) != bool(args.period):
        parser.error("Supply country and period together")
    try:
        engine = Inflation()
        if args.period:
            print(engine.month(args.country, args.period).model_dump_json(indent=2))
        else:
            print(json.dumps(generate(engine), default=str, indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
