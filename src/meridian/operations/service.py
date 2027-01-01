"""One serialized refresh with an immutable attempt directory and an atomic warehouse commit."""

import json
import shutil
from datetime import date
from uuid import uuid4

from meridian.backfill.archive import read, save
from meridian.ingest.contracts import check, now
from meridian.ingest.registry import Catalogue
from meridian.pit import open_history
from meridian.pit.journal import sync
from meridian.scope import COUNTRIES
from meridian.warehouse import build as warehouse
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .merge import HOME
from .pipeline import Session, update_source
from .plan import inventory, plan, settings

STATE = HOME / "state.json"


def can_publish(folder, meta):
    with connect(folder) as db:
        check(meta["tables"]["quarantine"]["rows"] == 0)
        present = db.execute("""SELECT DISTINCT country_iso3 FROM observations
            WHERE source='wdi' AND indicator='real_gdp_growth' AND value IS NOT NULL""").fetchall()
        check(set(COUNTRIES) <= {row[0] for row in present}, "active GDP coverage missing")
        check(
            db.execute("""SELECT count(*) FROM observations WHERE series_id='fred.USA.real_gdp'
                           AND value IS NOT NULL""").fetchone()[0]
            >= 60
        )
        check(
            db.execute("""SELECT count(*) FROM observed_inputs WHERE is_external_projection
                OR status!='published' OR record_class!='published'""").fetchone()[0]
            == 0
        )
        check(
            db.execute("""SELECT count(*) FROM source_quality WHERE duplicate_keys>0
                 OR NOT unit_consistent OR severity='error'""").fetchone()[0]
            == 0
        )


def monitor(folder, day, health):
    with connect(folder) as db:
        rows = records(
            db,
            """SELECT q.source,q.series_id,q.country_iso3,q.frequency,q.latest_period,
            q.latest_realized,q.stale_after_days,q.stale_status,r.indicator,r.provider_dataset,
            (SELECT max(CAST(left(o.source_published_at,10) AS DATE)) FROM observations o
              WHERE o.series_id=q.series_id) AS issue
            FROM source_quality q JOIN current_series r USING(series_id)
            WHERE NOT q.is_derived ORDER BY q.source,q.series_id""",
        )
    rows = [r for r in rows if r["country_iso3"] in COUNTRIES]
    for r in rows:
        source = r["source"]
        latest = r["latest_realized"]
        if source == "imf":
            latest = r["issue"]
        elif not latest and r["latest_period"] and r["frequency"] == "A":
            latest = date(r["latest_period"].year, 12, 31)
        age = (day - latest).days if latest else None
        current = health.get(source, {})
        state = (
            "unknown"
            if age is None or not r["stale_after_days"]
            else ("stale" if age > r["stale_after_days"] else "within_window")
        )
        if source == "alfred":
            state = "snapshot_only"
        r.update(
            age_days=age,
            stale_status=state,
            failed=r["series_id"] in current.get("failed", []),
            last_check=current.get("last_check"),
        )
    return rows


def mark(previous, results, cfg, day, complete=True, critical=False):
    state = dict(previous)
    for result in results:
        source = result["source"]
        was = previous.get(source, {})
        if result["status"] in {"manual", "not_due"}:
            continue
        failed = set(was.get("failed", []))
        checked = {x["series_id"] for x in result["runs"]}
        if result["status"] == "failed":
            failed.update(result["failed"])
        elif critical and result["status"] == "changed":
            result["status"] = "held"
            failed.update(checked)
        else:
            failed.difference_update(checked)
        current = dict(was, last_check=str(day), last_result=result["status"], failed=sorted(failed))
        if not failed and complete and result["status"] in {"unchanged", "changed"}:
            current["last_complete"] = str(day)
        state[source] = current
    return state


def decide(results, cfg):
    failures = [r for r in results if r["status"] == "failed"]
    if any(cfg["providers"][r["source"]]["core"] for r in failures):
        return 2
    return int(bool(failures))


def reconcile(root):
    """A lost control record never authorizes staged data for publication."""
    interrupted = []
    for path in sorted((root / "runs").glob("*/start.json")):
        if not (path.parent / "result.json").exists() and not (path.parent / "interrupted.json").exists():
            interrupted.append(path.parent.name)
            save(
                path.parent / "interrupted.json",
                {"run": path.parent.name, "found": now(), "action": "recheck from CURRENT"},
            )
    return interrupted


def perform(args):
    cfg = settings()
    cat = Catalogue()
    start = now()
    day = start.date()
    persisted = read(STATE) if STATE.exists() else {}
    health = persisted.get("sources", {})
    if not warehouse.POINTER.exists():
        if args.dry_run:
            print(json.dumps({"status": "bootstrap_required", "requests": 0, "writes": 0}))
            return 0
        # Requires an existing, reconciled Phase 03 archive. Never bootstrap by downloading history.
        check(not persisted, "missing active pointer, restore verified state")
        check(shutil.disk_usage("data").free >= cfg["reserve_bytes"] + cfg["transfer_bytes"], "low disk")
        warehouse.build(locked=True, before_commit=can_publish)
    folder, meta = warehouse.verify()
    can_publish(folder, meta)
    out_of_sync = persisted and persisted.get("snapshot") != meta["snapshot_id"]
    if out_of_sync:
        # A crash after CURRENT switched but before the health state was saved
        # must not advance a cadence on the basis of an unrelated snapshot.
        health = {k: {**v, "last_complete": None} for k, v in health.items()}
    check(day >= date.fromisoformat(meta["as_of"]), "clock precedes warehouse")
    latest, prior = inventory(folder)
    tasks = plan(cat, cfg, day, latest, health, args)
    if args.dry_run:
        for source, action, queries in tasks:
            print(
                json.dumps(
                    {
                        "source": source,
                        "action": action,
                        "series": len(queries),
                        "start": min((q.start for q in queries), default=None),
                        "end": max((q.end for q in queries), default=None),
                        "requests": 0,
                        "writes": 0,
                    },
                    default=str,
                )
            )
        return 0
    check(shutil.disk_usage("data").free >= cfg["reserve_bytes"] + cfg["transfer_bytes"], "low disk")
    interrupted = reconcile(HOME)
    if out_of_sync or interrupted:
        sync(open_history())
    uid = uuid4().hex
    run = HOME / "runs" / uid
    run.mkdir(parents=True)
    before = meta["snapshot_id"]
    save(
        run / "start.json",
        {
            "id": uid,
            "started": start,
            "snapshot": before,
            "plan": [
                {"source": s, "action": a, "queries": [q.model_dump(mode="json") for q in qs]}
                for s, a, qs in tasks
            ],
        },
    )

    def log(event, **values):
        line = json.dumps({"utc": now().isoformat(), "event": event, "run": uid, **values})
        with (run / "events.jsonl").open("a", encoding="utf8") as f:
            f.write(line + "\n")
        if args.verbose:
            print(line, flush=True)

    session = Session(cfg)
    results = []
    updates = []
    log("start", snapshot=before)
    for src, action, queries in tasks:
        if action != "due":
            results.append({"source": src, "status": action, "requests": 0})
            continue
        outcome, refs = update_source(
            src, queries, cat, cfg["providers"][src], prior, day, run, session, log, args.file
        )
        results.append(outcome)
        updates.extend(refs)
        log(
            "source",
            source=src,
            state=outcome["status"],
            requests=outcome["requests"],
            changed=len(refs),
            error=outcome.get("error"),
        )
        save(run / (src + ".json"), outcome)
    exit_code = decide(results, cfg)
    failure = None
    if updates and exit_code != 2:
        try:
            sync(open_history())
            chain = [*meta.get("refresh_runs", []), *updates]
            folder, meta, _ = warehouse.build(
                entries=chain, day=day, locked=True, before_commit=can_publish
            )
        except Exception as err:  # noqa: BLE001 - quarantine the candidate without logging inputs
            failure = "candidate_rejected:" + type(err).__name__
            exit_code = 2
            folder, meta = warehouse.verify()
    state = mark(
        health,
        results,
        cfg,
        day,
        complete=not (args.series or args.country or args.file or args.start or args.end),
        critical=exit_code == 2,
    )
    after = meta["snapshot_id"]
    if args.retry_failed:
        # A retry of a previously scoped query cannot advance provider-wide cadence.
        for result in results:
            src = result["source"]
            covered = {entry["series_id"] for entry in result.get("runs", [])}
            required = {item["series_id"] for item in latest if item["source"] == src}
            if not result.get("edition_check") and covered != required and src in state:
                state[src]["last_complete"] = health.get(src, {}).get("last_complete")
    freshness = monitor(folder, day, state)
    stale = sum(x["stale_status"] == "stale" for x in freshness)
    if any(x["failed"] for x in freshness):
        exit_code = max(exit_code, 1)
    if any(v.get("failed") and cfg["providers"][s]["core"] for s, v in state.items()):
        exit_code = 2
    log("complete", snapshot=after, exit_code=exit_code)
    report = {
        "run_id": uid,
        "started": start.isoformat(),
        "finished": now().isoformat(),
        "before": before,
        "snapshot": after,
        "published": after != before,
        "exit_code": exit_code,
        "requests": session.calls,
        "response_bytes": session.received,
        "stale_series": stale,
        "interrupted": interrupted,
        "results": results,
        "failure": failure,
        "free_bytes": shutil.disk_usage("data").free,
        "unresolved": sorted(k for k, v in state.items() if v.get("failed")),
    }
    save(run / "result.json", report)
    save(STATE, {"snapshot": after, "sources": state, "last_run": uid})
    save(HOME / "freshness.json", freshness)
    if after != before or out_of_sync or interrupted:
        sync(open_history())
        from .gate import module_assessment

        readiness, common, _ = module_assessment(day)
        save(HOME / "readiness.json", {"snapshot": after, "common_years": common, "matrix": readiness})
    print(
        json.dumps(
            {k: v for k, v in report.items() if k != "results"}
            | {"sources": {r["source"]: r["status"] for r in results}},
            default=str,
        )
    )
    return exit_code
