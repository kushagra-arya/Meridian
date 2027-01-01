"""Backfill CLI. Explicit plan and completed pilot required before general work."""

import csv
import io
import json
from datetime import date
from pathlib import Path

from meridian.ingest.contracts import Query, check
from meridian.ingest.runner import execute

from .archive import Campaign, HistoricalClient, Limit, atomic, writer
from .plan import Job, csv_bytes, describe, inventory, load, select

PLAN = Path("reports/03_backfill_plan.csv")
AMENDMENT = Path("reports/03_cutoff_amendment.csv")


def effective_jobs(jobs, cfg):
    """Replace only the unsupported final ALFRED day, never widen the plan."""
    if not AMENDMENT.exists():
        return jobs
    edits = {
        r["original_job"]: r for r in csv.DictReader(AMENDMENT.read_text(encoding="utf8").splitlines())
    }
    revised = []
    for job in jobs:
        item = edits.pop(job.key, None)
        if item:
            day = date.fromisoformat(item["effective_as_of"])
            check(
                job.kind == "latest_cutoff"
                and job.query.source == "alfred"
                and job.query.as_of == cfg.through
                and (cfg.through - day).days == 1
            )
            q = Query.model_validate({**job.query.model_dump(), "end": day, "as_of": day})
            job = Job(q, job.sid, job.kind)
            check(job.key == item["replacement_job"])
        revised.append(job)
    check(not edits)
    return revised


def register(actions):
    p = actions.add_parser("backfill", help="approved local historical collection")
    p.add_argument("--source")
    p.add_argument("--series")
    p.add_argument("--country")
    p.add_argument("--from", dest="start", type=date.fromisoformat)
    p.add_argument("--to", dest="end", type=date.fromisoformat)
    for flag in ("plan", "dry-run", "pilot", "resume", "report"):
        p.add_argument("--" + flag, action="store_true")


def run_job(cat, state, job, countries):
    source = job.query.source
    client = HistoricalClient(job, cat, state, countries)
    local_file = None
    adapter = None
    if source == "rbi":
        local_file = Path("data/manual") / state.cfg.manual[job.query.series]
        if not local_file.is_file():
            return "manual_input_missing"
    if source == "mospi":
        from .india import National

        adapter = National
    result = execute(
        cat, job.query, archive=state, client=client, local_file=local_file, adapter_type=adapter
    )
    state.checkpoint(job, result, client.counts)
    m = result.manifest
    if m.error:
        return m.error.code + ":" + str(m.error.http_status)
    return m.state


def collect(cat, state, selected, all_jobs):
    from collections import Counter

    state.recover(all_jobs + selected)
    grouped = {}
    for job in selected:
        q = job.query
        key = q.source, q.series, q.start, q.end
        grouped.setdefault(key, set()).add(q.country)
    skipped = 0
    stopped = set()
    outcomes = Counter()
    parent_jobs = {j.key for j in all_jobs}
    for i, job in enumerate(selected, 1):
        q = job.query
        if q.source in stopped:
            continue
        covering = None
        if job.key not in parent_jobs:
            covering = next(
                (
                    parent
                    for parent in all_jobs
                    if parent.sid == job.sid
                    and parent.kind == job.kind
                    and parent.query.as_of == q.as_of
                    and parent.query.start <= q.start
                    and q.end <= parent.query.end
                ),
                None,
            )
        if state.verify(job) or (covering and state.verify(covering)):
            skipped += 1
            continue
        countries = sorted(grouped[q.source, q.series, q.start, q.end])
        outcome = run_job(cat, state, job, countries)
        outcomes[outcome] += 1
        if outcome not in ("success", "empty", "manual_input_missing"):
            if outcome.endswith((":401", ":403", ":429")) or outcome.startswith(
                ("credential_required", "authentication", "budget", "size_cap", "release_changed")
            ):
                stopped.add(q.source)
            if outcomes[outcome] >= 3 and outcome.startswith("invalid_payload"):
                stopped.add(q.source)
        if i % 10 == 0 or outcome != "success" or len(selected) <= 5:
            print(
                i, len(selected), job.sid, q.start, outcome, "requests", state.calls.total(), flush=True
            )
    print(
        json.dumps(
            {
                "outcomes": outcomes,
                "skipped": skipped,
                "stopped": sorted(stopped),
                "requests": state.calls.total(),
                "download_bytes": state.bytes,
            }
        ),
        flush=True,
    )
    return int(bool(stopped or set(outcomes) - {"success", "empty"}))


def command(args):
    try:
        return dispatch(args)
    except (Limit, ValueError, OSError, KeyError, TypeError) as error:
        # Never print validation errors containing arbitrary provider or local input.
        reason = str(error) if isinstance(error, Limit) else type(error).__name__
        print(
            json.dumps(
                {
                    "state": "stopped",
                    "reason": reason,
                    "action": "Check plan, pilot, local writer lock, checksums and budgets before resuming.",
                }
            )
        )
        return 2


def validate_plan(content):
    """A changed credential presence must not prevent offline verification or isolate other sources."""

    def scope(data):
        for row in csv.DictReader(io.StringIO(data)):
            row.pop("dependency")
            yield row

    check(
        PLAN.is_file() and list(scope(PLAN.read_text(encoding="utf8"))) == list(scope(content.decode())),
        "review plan before execution",
    )


def dispatch(args):
    cat, cfg = load()
    root = Path("data/backfill") / str(cfg.archive)
    jobs = inventory(cat, cfg)
    rows = list(describe(cat, cfg, jobs))
    content = csv_bytes(rows)
    jobs = effective_jobs(jobs, cfg)
    selected = select(cat, jobs, args)
    if args.plan or args.dry_run:
        if args.plan and not args.dry_run:
            if PLAN.exists():
                validate_plan(content)
            else:
                atomic(PLAN, content)
        part = list(describe(cat, cfg, selected))
        print(
            json.dumps(
                {
                    "planned_jobs": len(selected),
                    "estimated_requests": sum(x["estimated_requests"] for x in part),
                    "estimated_observations": sum(x["estimated_observations"] for x in part),
                    "estimated_bytes": sum(x["estimated_bytes"] for x in part),
                    "network": False,
                }
            )
        )
        return 0
    validate_plan(content)
    with writer(root):
        state = Campaign(root, cfg)
        if args.report:
            from .report import report

            check(state.success or state.calls, "no local campaign to report")
            state.recover(jobs)
            report(cat, state, jobs)
            return 0
        if state.calls and not args.resume:
            print(
                json.dumps(
                    {
                        "state": "stopped",
                        "reason": "Existing campaign. Use --resume to verify and skip complete jobs.",
                    }
                )
            )
            return 2
        if not args.pilot:
            state.recover(jobs)
            check(
                all(state.verify(j) and state.success[j.key]["records"] > 0 for j in jobs if j.pilot),
                "complete and verify pilot first",
            )
        return collect(cat, state, selected, jobs)
