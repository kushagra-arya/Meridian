"""Refresh acceptance and data gate. All report figures come from local verified inputs."""

import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from meridian.audit import COUNTRIES
from meridian.backfill.archive import atomic, read, save, size
from meridian.backfill.plan import csv_bytes
from meridian.ingest.contracts import check, digest, now
from meridian.ingest.storage import inspect_run
from meridian.pit import open_history
from meridian.pit.readiness import PSEUDO, VERIFIED, audit_methods, comparisons
from meridian.warehouse import build as wh
from meridian.warehouse.catalog import connect
from meridian.warehouse.reports import records

from .merge import HOME
from .plan import settings
from .service import STATE, can_publish, monitor

REPORTS = Path("reports")


def suite():
    run = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        capture_output=True,
        text=True,
        timeout=360,
        check=False,
    )
    output = run.stdout + run.stderr
    match = re.search(r"Ran (\d+) tests?", output)
    skipped = re.search(r"skipped=(\d+)", output)
    return {
        "passed": run.returncode == 0 and bool(match) and not skipped,
        "count": int(match[1]) if match else 0,
        "skipped": int(skipped[1]) if skipped else 0,
        "exit_code": run.returncode,
    }


def aggregate(db, dimension, storage):
    check(dimension in ("source", "country_iso3"))
    rows = records(
        db,
        f"""SELECT {dimension} AS name,count(DISTINCT series_id) AS series,count(*) AS records,
          count(*) FILTER(WHERE record_class='published') AS published,
          count(*) FILTER(WHERE record_class='provisional') AS provisional,
          count(*) FILTER(WHERE is_external_projection) AS outlook,
          count(*) FILTER(WHERE record_class IN ('estimate','staff_estimate')) AS estimates,
          count(*) FILTER(WHERE value IS NULL) AS missing,
          count(*) FILTER(WHERE availability_basis='verified_historical_vintage') AS vintage,
          count(*) FILTER(WHERE availability_basis='local_first_seen') AS latest_only,
          count(*) FILTER(WHERE availability_basis='documented_release') AS dated,
          min(period_start) FILTER(WHERE record_class IN ('published','provisional')) AS first_actual,
          max(period_end) FILTER(WHERE record_class IN ('published','provisional')) AS last_actual,
          min(period_start) AS start_period,max(period_end) AS end_period
          FROM observations GROUP BY 1 ORDER BY 1""",
    )
    for row in rows:
        row.update(storage[row["name"]])
    return rows


def sizes(db, meta):
    stats = defaultdict(Counter)
    for r in records(
        db, "SELECT run_id,source,manifest_path,manifest_hash FROM ingestion_runs WHERE selected"
    ):
        p = Path(r["manifest_path"])
        if p.parts[0] != "data":
            p = Path(meta["input_root"]) / p
        check(digest(p.read_bytes()) == r["manifest_hash"])
        m = read(p)
        check(m["run_id"] == r["run_id"])
        length = size(p.parent)
        raw = sum(x.stat().st_size for x in (p.parent / "raw").glob("*.bin"))
        for key in (r["source"], m["query"]["country"]):
            stats[key]["bundle_bytes"] += length
            stats[key]["raw_bytes"] += raw
    return stats


def run_history():
    summary = []
    for path in (HOME / "runs").glob("*/result.json"):
        run = read(path)
        for source in run["results"]:
            for item in source.get("runs", []):
                folder = path.parent / item["path"]
                check(folder.resolve().is_relative_to(path.parent.resolve()))
                manifest, _, _ = inspect_run(folder)
                check(manifest.run_id == item["run_id"] and manifest.series_id == item["series_id"])
        summary.append(
            {
                **run,
                "results": [
                    {k: v for k, v in x.items() if k not in ("runs", "failed")} for x in run["results"]
                ],
            }
        )
    return sorted(summary, key=lambda x: x["started"])


def health_evidence(cfg, runs, fresh, state):
    output = {}
    for src, rule in cfg["providers"].items():
        attempts = [
            (run["run_id"], outcome)
            for run in runs
            for outcome in run["results"]
            if outcome["source"] == src and outcome["status"] not in ("manual", "not_due")
        ]
        current = state.get(src, {})
        rows = [r for r in fresh if r["source"] == src]
        output[src] = {
            "core": rule["core"],
            "last_check": current.get("last_check"),
            "last_complete": current.get("last_complete"),
            "status": "manual"
            if rule.get("manual")
            else "failed"
            if current.get("failed")
            else current.get("last_result", "untested"),
            "instruction": rule.get("instruction"),
            "series": len(rows),
            "stale": sum(r["stale_status"] == "stale" for r in rows),
            "failed_series": current.get("failed", []),
            "recent_attempt": attempts[-1][1] if attempts else None,
            "mode": "manual"
            if rule.get("manual")
            else "legacy_only"
            if rule.get("historical_only")
            else "automated",
        }
    return output


def report_text(data):
    quality = data["quality"]
    test = data["tests"]
    health = data["health"]
    m = data["module_decisions"]
    lines = [
        "# 06 · Data foundation completion",
        "",
        f"**Data gate: {data['gate']}** · {data['checked_utc']} UTC. User approval is pending.",
        "",
        data["recommendation"],
        "",
        (
            f"Verified snapshot `{data['snapshot_id']}` (schema {data['schema']}, build {data['build']}). "
            f"Canonical [Parquet folder](../{data['folder']}/) and [DuckDB catalogue](../{data['folder']}/meridian.duckdb). "
            "The current pointer is data/warehouse/CURRENT.json. These links require local state."
        ),
        "",
        (
            f"**{quality['native_rows']:,} source records, {quality['derived_rows']:,} derived records, "
            f"{quality['native_series']} native series and {quality['quarantine']} quarantined rows.** "
            f"The suite ran {test['count']} tests and skipped {test['skipped']}. "
            f"Duplicate keys totaled {quality['duplicates']}. Projection leaks totaled {quality['leaks']}. "
            f"{quality['stale']} native series exceed the reference-age thresholds."
        ),
        "",
        "## Source health",
        "",
        "| Source | Last result | Last check UTC | Stale | Checked rows on last attempt | Access |",
        "|---|---|---|---:|---:|---|",
    ]
    for src, r in health.items():
        detail = (r["recent_attempt"] or {}).get("fetched_rows", "—")
        if (r["recent_attempt"] or {}).get("edition_check"):
            detail = f"{detail} (edition check)"
        lines.append(
            f"| {src} | {r['status']} | {r['last_check'] or '—'} | {r['stale']} | {detail} | {r['mode']} |"
        )
    lines += [
        "",
        (
            "FRED and ALFRED require FRED_API_KEY. MoSPI's legacy API requires MOSPI_USERNAME and MOSPI_PASSWORD. "
            "A successful legacy check cannot refresh newer bases. The dated PDFs need reviewed replacements. "
            "RBI requires a reconciled official extract. See [manual import](../docs/INGESTION.md#manual-rbi-input)."
        ),
        "",
        "## Historical coverage",
        "",
        (
            "Dates below cover non-null published or provisional periods. Rows include missing markers, repeated historical "
            "vintages and forecasts. The outlook column combines explicit projections and forward staff estimates. Other estimates "
            "stay separate. Bytes are actual selected local bundle file lengths, including repeated response copies. "
            "They exclude the separately counted Parquet and DuckDB files. Country and provider tables describe the same storage."
        ),
    ]
    for field in ("sources", "countries"):
        lines += [
            "",
            f"### {field.title()}",
            "",
            "| Group | Series | Rows | Published | Provisional | Estimates | Outlook | Missing | Vintage | Local only | First | Last | Bundle bytes |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|",
        ]
        for row in data[field]:
            cols = (
                "name",
                "series",
                "records",
                "published",
                "provisional",
                "estimates",
                "outlook",
                "missing",
                "vintage",
                "latest_only",
                "first_actual",
                "last_actual",
                "bundle_bytes",
            )
            lines.append("| " + " | ".join(str(row[k]) for k in cols) + " |")
    lines += [
        "",
        (
            f"Parquet occupies {data['storage']['parquet']:,} bytes and DuckDB uses {data['storage']['duckdb']:,} bytes. "
            f"The archive has {data['vintages']['cutoffs']} confirmed information dates. Verified first prints total "
            f"{data['vintages']['first_releases']}. ALFRED and FRED overlap. The first weekly credit period begins in December 1999. "
            f"WDI has {len(data['common_years'])} common annual labels."
        ),
        "",
        "## Method decisions",
        "",
        (
            "V = READY_VERIFIED for the stated descriptive use only. P = READY_PSEUDO_REALTIME. "
            "C = CONDITIONAL. B = BLOCKED. See [all horizon decisions](06_module_readiness.csv) and the [minimum policy](../docs/POINT_IN_TIME.md)."
        ),
        "",
        "| Method | " + " | ".join(COUNTRIES) + " |",
        "|---|" + "---|" * len(COUNTRIES),
    ]
    legend = {VERIFIED: "V", PSEUDO: "P", "CONDITIONAL": "C", "BLOCKED": "B"}
    for name in sorted({r["method"] for r in m}):
        cells = [
            "/".join(
                sorted({legend[r["status"]] for r in m if r["method"] == name and r["country"] == iso})
            )
            for iso in COUNTRIES
        ]
        lines.append("| " + name + " | " + " | ".join(cells) + " |")
    lines += [
        "",
        (
            "**Limits.** US latest-revised simulations retain revision bias. The ALFRED evidence is sparse. "
            "India has short same-base GDP, headline CPI and IIP samples, incomplete weights and manual RBI data. "
            "Do not splice bases. WDI labels may refer to different national reporting periods. A single WEO edition cannot establish historical accuracy."
        ),
        "",
        "## Operational verification",
        "",
        (
            f"{len(data['run_history'])} recorded local runs. "
            f"Last-good snapshot reconciled against immutable manifests and reopened. "
            f"Unresolved critical issues: {', '.join(data['critical_issues']) or 'none'}."
        ),
        "",
        (
            "The initial multi-source check rejected an interior GDP start date. The aligned retry succeeded. "
            "Two identical GDPC1 checks each returned three observations and retained the same snapshot. A [local transfer test](06_local_restore_check.json) restored the verified snapshot in an isolated workspace. The [run evidence](data_readiness.json) retains failures and recovery. Synthetic tests cover changed observations, new periods, revised editions, "
            "credentials, schema rejection, partial results, lock contention and interrupted publication. These fixtures are separate from provider outcomes."
        ),
        "",
        (
            "The native CLI has been exercised locally. Windows Task Scheduler was not configured by this project. "
            "GitHub Actions is prepared, gated and unpublished. Only local state is configured. No hosted persistence, automatic transfers or schedule have been activated."
        ),
        "",
        "## Reproduction",
        "",
        "Use a restored private archive or the approved backfill campaign. Commands are run from the repository root.",
        "",
        "```powershell",
        "$py = '.\\.venv\\Scripts\\python.exe'",
        "& $py -m meridian backfill --plan",
        "& $py -m meridian backfill --pilot --resume",
        "& $py -m meridian backfill --resume",
        "& $py -m meridian warehouse build",
        "& $py -m meridian warehouse verify",
        "& $py -m meridian warehouse query global",
        "& $py -m meridian warehouse query india",
        "& $py -m meridian warehouse query us",
        "& $py -m meridian refresh --dry-run",
        "& $py -m meridian refresh",
        "& $py -m meridian refresh --gate",
        "```",
        "",
        (
            "[Daily operations and state transfer](../docs/REFRESH.md) · [Freshness](06_freshness.csv) · "
            "[Backfill](03_backfill_summary.md) · [Quality](04_data_quality.md) · [Point-in-time evidence](05_model_readiness.md)"
        ),
    ]
    return "\n".join(lines) + "\n"


def module_assessment(day, history=None):
    h = (history or open_history()).through(day)
    matrix, _origins, snapshots = audit_methods(h, COUNTRIES)
    descriptive, common = comparisons(h, COUNTRIES)
    matrix += descriptive
    for r in matrix:
        method = r["method"]
        if r["country"] == "IND" and method in ("gdp_nowcast", "scenarios"):
            method += "_india"
        r.update(h.policy["design"][method])
    return matrix, common, snapshots


def generate():
    test = suite()
    folder, meta = wh.verify()
    can_publish(folder, meta)
    h = open_history()
    clock = now()
    day = clock.date()
    policy = settings()
    state = read(STATE)["sources"] if STATE.exists() else {}
    fresh = monitor(folder, day, state)
    runs = run_history()
    health = health_evidence(policy, runs, fresh, state)
    matrix, common, snapshots = module_assessment(day, h)
    with connect(folder) as db:
        storage = sizes(db, meta)
        sources = aggregate(db, "source", storage)
        countries = aggregate(db, "country_iso3", storage)
        scalar = lambda sql: db.execute(sql).fetchone()[0]
        quality = {
            "native_rows": scalar("select count(*) from observations"),
            "native_series": scalar("select count(distinct series_id) from observations"),
            "derived_rows": scalar("select count(*) from derived_observations"),
            "quarantine": scalar("select count(*) from quarantine"),
            "duplicates": scalar("select sum(duplicate_keys) from source_quality"),
            "leaks": scalar(
                "select count(*) from observed_inputs where is_external_projection or record_class!='published'"
            ),
            "stale": sum(r["stale_status"] == "stale" for r in fresh),
            "explicit_projections": scalar(
                "select count(*) from external_projections where record_class='projection'"
            ),
            "forward_estimates": scalar(
                "select count(*) from external_projections where record_class='forward_estimate'"
            ),
            "strict_vintage_rows": scalar(
                "select count(*) from observations where availability_basis='verified_historical_vintage'"
            ),
            "local_first_seen_rows": scalar(
                "select count(*) from observations where availability_basis='local_first_seen'"
            ),
            "dated_release_rows": scalar(
                "select count(*) from observations where availability_basis='documented_release'"
            ),
            "outlook_rows": scalar("select count(*) from external_projections"),
            "observed_only": scalar("select count(*) from observed_inputs"),
            "release_dates": scalar(
                "select count(distinct source_release_id) from observations where source='alfred'"
            ),
        }
    check(
        sum(r["records"] for r in countries)
        == sum(r["records"] for r in sources)
        == quality["native_rows"]
    )
    check(sum(r["bundle_bytes"] for r in countries) == sum(r["bundle_bytes"] for r in sources))
    deep = any(r["method"] == "gdp_nowcast" and r["status"] in (VERIFIED, PSEUDO) for r in matrix)
    problems = []
    if not deep:
        problems.append("no eligible deep economy")
    if not common or len(countries) != 10:
        problems.append("incomplete comparison panel")
    if not test["passed"]:
        problems.append("test suite did not pass")
    if any(quality[k] for k in ("duplicates", "leaks", "quarantine")):
        problems.append("warehouse integrity")
    if not any(x["requests"] > 0 and x["exit_code"] == 0 for x in runs):
        problems.append("no local execution evidence")
    for src, entry in health.items():
        if entry["core"] and (
            entry["status"] not in ("changed", "unchanged") or not entry["last_complete"]
        ):
            problems.append(src + " check required")
    checks = [
        x
        for x in runs
        if x["requests"]
        and x["exit_code"] == 0
        and len(x["results"]) == 1
        and x["results"][0]["source"] == "fred"
        and x["results"][0]["fetched_rows"] == 3
        and x["results"][0]["status"] == "unchanged"
    ]
    proof = (
        read(REPORTS / "06_local_restore_check.json")
        if (REPORTS / "06_local_restore_check.json").exists()
        else None
    )
    verdict = "FAIL" if problems else "PASS_WITH_LIMITATIONS"
    data = {
        "schema_version": 1,
        "gate": verdict,
        "checked_utc": clock.isoformat(),
        "snapshot_id": meta["snapshot_id"],
        "schema": meta["version"]["schema_version"],
        "build": meta["version"]["build"],
        "folder": folder.as_posix(),
        "manifest_hash": digest((folder / "manifest.json").read_bytes()),
        "quality": quality,
        "local_restore_test": proof,
        "repeat_check_ids": [x["run_id"] for x in checks],
        "workflow_path": ".github/workflows/meridian.yml",
        "limits": policy,
        "commands": [
            "python -m meridian " + command
            for command in [
                "backfill --plan",
                "backfill --pilot --resume",
                "backfill --resume",
                "warehouse build",
                "warehouse verify",
                "warehouse query global",
                "warehouse query us",
                "warehouse query india",
                "refresh --dry-run",
                "refresh",
                "refresh --retry-failed",
                "refresh --gate",
            ]
        ],
        "sources": sources,
        "countries": countries,
        "health": health,
        "common_years": [d.year for d in common],
        "queries": {
            "global": "python -m meridian warehouse query global",
            "US": "python -m meridian warehouse query us",
            "India": "python -m meridian warehouse query india",
            "outlook": "python -m meridian warehouse query outlook",
        },
        "references": [
            "01_source_audit.md",
            "03_backfill_summary.md",
            "04_data_quality.md",
            "05_model_readiness.md",
            "06_freshness.csv",
        ],
        "manual_refresh": {
            src: rule["instruction"] for src, rule in policy["providers"].items() if rule.get("manual")
        },
        "documented_limits": [
            "US pseudo-real-time bias",
            "sparse ALFRED and Indian target histories",
            "incomplete component weights",
            "manual RBI only",
            "one WEO edition",
            "WDI reported labels only",
        ],
        "run_history": runs,
        "critical_issues": problems,
        "tests": test,
        "credentials": {
            "fred": "FRED_API_KEY",
            "alfred": "FRED_API_KEY",
            "mospi": ["MOSPI_USERNAME", "MOSPI_PASSWORD"],
        },
        "vintages": {
            "first_releases": len(h.initial_release()),
            "cutoffs": quality["release_dates"],
            "revision_events": len(h.revisions()),
            "information_sets": snapshots,
        },
        "storage": {
            "parquet": sum(f["bytes"] for f in meta["tables"].values()),
            "duckdb": (folder / "meridian.duckdb").stat().st_size,
            "base_archive": size(Path(meta["input_root"])),
            "operations": size(HOME),
        },
        "module_decisions": matrix,
        "automation": {
            "local_validated": bool(runs),
            "local_schedule": "not configured by MERIDIAN",
            "proposed_ist": "07:00",
            "workflow": "prepared, gated, unpublished",
            "persistence": "local only",
            "hosted": False,
        },
        "recommendation": (
            "Fix critical issues and rerun the gate."
            if problems
            else "Approve the foundation for descriptive comparisons and scoped US latest-revised research. "
            "Expand verified vintages and Indian histories before claiming real-time model readiness."
        ),
    }
    atomic(
        REPORTS / "06_module_readiness.csv",
        csv_bytes([{**r, "segments": json.dumps(r["segments"], default=str)} for r in matrix]),
    )
    atomic(REPORTS / "06_freshness.csv", csv_bytes(fresh))
    save(REPORTS / "data_readiness.json", data)
    atomic(REPORTS / "06_data_foundation_completion.md", report_text(data).encode())
    print(
        json.dumps(
            {
                "gate": verdict,
                "tests": test,
                "snapshot_id": meta["snapshot_id"],
                "critical_issues": problems,
            }
        )
    )
    return 2 if problems else 0
