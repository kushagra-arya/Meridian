"""Small JSON-lines CLI for approved, explicitly bounded ingestion."""

import json
from collections import Counter
from itertools import product
from pathlib import Path

from meridian.scope import COUNTRIES

from .contracts import Query, check
from .registry import Catalogue
from .runner import execute
from .storage import validate_path

COMMANDS = {"providers", "catalog", "fetch", "smoke", "validate-payload", "import-rbi"}


def register(actions):
    actions.add_parser("providers", help="show enabled, manual and blocked routes")
    catalog = actions.add_parser("catalog", help="show approved series and intake status")
    catalog.add_argument("--source")
    catalog.add_argument("--country")
    smoke = actions.add_parser("smoke", help="run the fixed, small online checks serially")
    smoke.add_argument("--source")
    smoke.add_argument("--dry-run", action="store_true")
    smoke.add_argument("--limit", type=int, default=2)
    validate = actions.add_parser("validate-payload", help="verify a complete local run and checksums")
    validate.add_argument("path", type=Path)
    for command in ("fetch", "import-rbi"):
        parser = actions.add_parser(command, help="one approved series, inclusive date bounds")
        if command == "fetch":
            parser.add_argument("--source", required=True)
            parser.add_argument("--country", required=True)
            parser.add_argument("--as-of")
        else:
            parser.set_defaults(source="rbi", country="IND", as_of=None)
            parser.add_argument("--file", type=Path, required=True)
        parser.add_argument("--series", required=True)
        parser.add_argument("--from", dest="start", required=True)
        parser.add_argument("--to", dest="end", required=True)
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument("--dry-run", action="store_true")


def log(**fields):
    print(json.dumps(fields, default=str), flush=True)


def command(args):
    try:
        return dispatch(args)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        log(
            state="rejected",
            code=type(exc).__name__,
            message="Check the approved selection, limits, configuration and artifact paths.",
        )
        return 2


def dispatch(args):
    if args.action == "validate-payload":
        manifest = validate_path(args.path)
        log(validation="passed", run_id=manifest.run_id, state=manifest.state, records=manifest.records)
        return 0
    catalog = Catalogue()
    cfg = catalog.settings
    if args.action == "providers":
        counts = Counter(e.source for e in catalog.entries.values() if e.country_iso3 in COUNTRIES)
        for source, policy in cfg.providers.items():
            log(source=source, mode=policy.mode, mappings=counts[source], raw=policy.retain_raw)
        for source, reason in cfg.disabled.items():
            log(source=source, mode="disabled", reason=reason)
        return 0
    if args.action == "catalog":
        selected = {id(row): catalog.entries[key] for key, row in catalog.mappings.items()}
        for row in catalog.rows:
            if row["country_iso3"] not in COUNTRIES:
                continue
            reg = selected.get(id(row))
            source = reg.source if reg else row["provider"].lower()
            if args.source and args.source != source:
                continue
            if args.country and args.country != row["country_iso3"]:
                continue
            if reg:
                log(mode=cfg.providers[source].mode, **reg.model_dump())
            else:
                route = {
                    "BLS": "bls",
                    "Federal Reserve Board": "h10",
                    "RBI": "rbi-api",
                }.get(row["provider"])
                if not route:
                    if row["frequency"] == "basket":
                        route = "mospi-weights"
                    elif row["receipt_id"] == "cpi_item":
                        route = "mospi-items"
                    elif row["canonical_indicator_id"] == "cpi_headline_linked":
                        route = "mospi-linked"
                log(
                    mode="disabled",
                    source=source,
                    country=row["country_iso3"],
                    indicator=row["canonical_indicator_id"],
                    audit_status=row["status"],
                    reason=cfg.disabled.get(route, "Review selection and provider allowlist."),
                )
        return 0
    if args.source and args.source not in cfg.providers:
        log(state="disabled", reason=cfg.disabled.get(args.source, "Unknown route. Run providers."))
        return 2
    if args.source == "rbi" and args.action != "import-rbi":
        log(state="manual_only", reason="Use import-rbi with an approved local extract")
        return 2
    if args.action == "smoke":
        selection = [
            Query(
                source=src,
                country=iso,
                series=code,
                start=start,
                end=end,
                as_of=extra[0] if extra else None,
                limit=args.limit,
            )
            for src, iso, code, start, end, *extra in cfg.smoke
            if iso in COUNTRIES and (not args.source or args.source == src)
        ]
        check(selection and args.limit <= 2)
    elif args.source == "wdi":
        countries = list(dict.fromkeys(args.country.split(",")))
        codes = list(dict.fromkeys(args.series.split(",")))
        check(len(countries) * len(codes) <= 10)
        selection = [
            Query(source="wdi", country=country, series=code, start=args.start, end=args.end,
                  as_of=args.as_of, limit=args.limit)
            for country, code in product(countries, codes)
        ]
    else:
        selection = [
            Query(
                source=args.source,
                country=args.country,
                series=args.series,
                start=args.start,
                end=args.end,
                as_of=args.as_of,
                limit=args.limit,
            )
        ]
    failed = False
    clocks = {}
    check(all(q.country in COUNTRIES for q in selection), "country outside active product scope")
    planned = [(q, catalog.resolve(q)) for q in selection]
    blocked = set()
    for query, reg in planned:
        host = cfg.providers[query.source].host
        if host in blocked:
            log(state="skipped", series=reg.series_id, reason="prior refusal or rate limit")
            continue
        if args.dry_run:
            log(state="planned", series=reg.series_id, query=query.model_dump(), writes=0, requests=0)
            continue
        result = execute(catalog, query, clocks=clocks, local_file=getattr(args, "file", None))
        log(**result.summary())
        error = result.manifest.error
        if error and (error.http_status in (401, 403, 429) or error.code in
                      {"credential_required", "authentication"}):
            blocked.add(host)
        failed |= result.manifest.state == "failed" or (
            args.action == "smoke" and result.manifest.state != "success"
        )
    return int(failed)
