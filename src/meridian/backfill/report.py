"""Reconstruct coverage from committed local manifests. Never count phase 02 smoke data."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from meridian.ingest.contracts import check, digest, now
from meridian.ingest.storage import inspect_run

from .archive import atomic, read, size
from .plan import csv_bytes, periods


def stats(rows):
    valid = [r for r in rows if r.status != "missing"]
    unique = {(r.series_id, r.period_start) for r in rows}
    return {
        "rows": len(rows),
        "non_null": len(valid),
        "missing": len(rows) - len(valid),
        "distinct_periods": len(unique),
        "repeated_period_rows": len(rows) - len(unique),
        "earliest": min((str(r.period_start) for r in valid), default=None),
        "latest": max((str(r.period_start) for r in valid), default=None),
    }


def summary(cat, state, jobs):
    per_source = defaultdict(Counter)
    observations = defaultdict(dict)
    dates = defaultdict(set)
    expected = Counter()
    gaps = []

    def gap(sid, reason, detail):
        gaps.append({"series_id": sid, "reason": reason, "detail": detail})

    index = []
    counts = defaultdict(dict)
    definitions = defaultdict(set)
    included = set()
    job_index = []
    registry_bases = {}
    for job in jobs:
        q = job.query
        sid = job.sid
        reg = cat.entries[sid]
        src = q.source
        if src in ("rbi", "mospi-release"):
            mapping = cat.mappings[sid]
            audit_id = job.kind if src == "mospi-release" else mapping["receipt_id"]
            expected[sid] += len(cat.evidence[audit_id]["coverage"][mapping["receipt_series"]])
        else:
            expected[sid] += periods(reg, q)
        if not state.verify(job):
            gap(
                sid,
                "uncollected",
                job.kind + " " + str(q.start) + " to " + str(q.end) + " " + str(q.as_of or ""),
            )
            continue
        item = state.success[job.key]
        manifest, stored, rows = inspect_run(state.home / item["path"])
        registry_bases[sid] = stored.base_year
        included.add(manifest.run_id)
        job_index.append(
            {
                "job": job.key,
                "series_id": sid,
                "kind": job.kind,
                "start": q.start,
                "end": q.end,
                "as_of": q.as_of,
                "run_id": manifest.run_id,
                "state": manifest.state,
                "records": len(rows),
                "missing": sum(row.status == "missing" for row in rows),
                "path": item["path"],
                "sha256": item["manifest_sha256"],
            }
        )
        totals = per_source[src]
        totals["jobs"] += 1
        totals["rows_in_bundles"] += len(rows)
        totals["duplicates_within_inputs"] += manifest.duplicates
        if not rows:
            gap(sid, "empty_response", f"{q.start}..{q.end} as_of={q.as_of}")
        if src in ("mospi-release", "rbi"):
            counts[src][job.key] = len(rows)
        else:
            counts[src].update(item["source_rows"])
        if q.as_of and rows:
            dates[sid].add(str(q.as_of))
        for row in rows:
            if row.slot in observations[sid]:
                check(row.version == observations[sid][row.slot].version, "conflicting release slot")
                totals["duplicate_slots"] += 1
                continue
            observations[sid][row.slot] = row
            if row.source_release_id:
                definitions[src].add(row.source_release_id)
            if src == "imf":
                bucket = "future" if int(row.period_label_native) > state.cfg.through.year else row.status
                index.append(
                    {
                        "series_id": sid,
                        "period": row.period_label_native,
                        "release": row.source_release_id,
                        "status": row.status,
                        "partition": bucket,
                        "cutoff": row.attributes.get("latest_actual"),
                        "flags": "|".join(row.quality_flags),
                        "run_id": manifest.run_id,
                    }
                )
        if job.kind == "release_day" and rows:
            latest = rows[0].attributes.get("latest_vintage_on_or_before_cutoff")
            if latest != str(q.as_of):
                gap(
                    sid,
                    "release_date_unconfirmed",
                    f"requested {q.as_of}, last provider vintage {latest}",
                )
    metrics = {}
    country_data = defaultdict(list)
    for sid, reg in cat.entries.items():
        rows = list(observations[sid].values())
        if sid not in expected:
            gap(sid, "outside_selection", "No ALFRED cutoff selected for this series")
            continue
        observed = stats(rows)
        info = dict(
            source=reg.source,
            country=reg.country_iso3,
            series_id=sid,
            provider_code=reg.provider_series_id,
            frequency=reg.frequency,
            base_year=registry_bases.get(sid, reg.base_year),
            expected_reference_slots=expected[sid],
            **observed,
            cutoffs=len(dates[sid]),
            estimated_rows=sum(r.status == "estimate" for r in rows),
            projection_rows=sum(r.status == "projected" for r in rows),
            future_weo_rows=sum(
                reg.source == "imf" and r.period_start.year > state.cfg.through.year for r in rows
            ),
        )
        metrics[sid] = info
        country_data[reg.source, reg.country_iso3].extend(rows)
        if info["missing"]:
            gap(sid, "explicit_missing", str(info["missing"]) + " source missing markers retained")
        if info["rows"] < expected[sid] and reg.source not in {"rbi", "mospi-release", "alfred"}:
            gap(
                sid,
                "shorter_than_window",
                f"{info['rows']} returned vs {expected[sid]} calendar slots. Check endpoints and source gaps.",
            )
        if reg.source in {"mospi-release", "rbi"}:
            gap(sid, "sparse_publication", "Reviewed statements only. No full historical feed.")
        if reg.source == "imf" and any("projection_split_unconfirmed" in r.quality_flags for r in rows):
            gap(
                sid,
                "WEO_classification",
                "Unconfirmed forecast split kept as staff estimates. Future periods segregated.",
            )
        if reg.source == "alfred":
            gap(sid, "limited_vintages", "Selected cutoffs only. No complete first-print panel.")
    approved = {id(m) for m in cat.mappings.values()}
    for row in cat.rows:
        if id(row) not in approved:
            gap(
                row["provider"] + "." + row["country_iso3"] + "." + row["canonical_indicator_id"],
                "excluded",
                row["status"] + " in audit, outside Phase 02 allowlist",
            )
    ledger = []
    failures = []
    for path in sorted((state.home / "requests").glob("*.json")):
        r = read(path)
        entry = per_source[r["source"]]
        entry["requests"] += 1
        entry["response_bytes"] += r.get("bytes", 0)
        if r.get("http") != 200:
            entry["failed_requests"] += 1
            failures.append(r)
        ledger.append(r)
    for path in sorted(state.root.glob("*/*/*/manifest.json")):
        m, reg, rows = inspect_run(path.parent)
        check(path.parent.name == m.run_id)
        ev = read(state.home / "events" / (m.run_id + ".json"))
        check(ev["manifest_sha256"] == digest(path.read_bytes()) and ev["records"] == len(rows))
        t = per_source[m.query.source]
        t["bundles"] += 1
        t["bundle_bytes"] += size(path.parent)
        t["raw_bytes"] += sum(x.stat().st_size for x in (path.parent / "raw").glob("*.bin"))
        t["bundle_files"] += sum(x.is_file() for x in path.parent.rglob("*"))
        if m.state == "failed":
            t["failed_runs"] += 1
            failures.append(
                {
                    "source": m.query.source,
                    "series_id": m.series_id,
                    "run": m.run_id,
                    "code": m.error.code,
                    "http": m.error.http_status,
                    "as_of": m.query.as_of,
                }
            )
    sources = {}
    for source, totals in sorted(per_source.items()):
        for key in (
            "raw_bytes",
            "failed_requests",
            "requests",
            "response_bytes",
            "failed_runs",
            "bundle_bytes",
        ):
            totals.setdefault(key, 0)
        values = [r for (s, _), items in country_data.items() if source == s for r in items]
        sources[source] = dict(
            **totals,
            **stats(values),
            series=len({r.series_id for r in values}),
            status_counts=dict(Counter(r.status for r in values)),
            expected_reference_slots=sum(v for k, v in expected.items() if k.startswith(source + ".")),
            unique_raw_bytes=sum(
                {p.name: p.stat().st_size for p in (state.root / source).glob("*/*/raw/*.bin")}.values()
            ),
            source_rows=sum(counts[source].values()),
            releases=sorted(definitions[source]),
        )
    country = []
    for (src, iso), items in sorted(country_data.items()):
        country.append(
            dict(source=src, country=iso, series=len({x.series_id for x in items}), **stats(items))
        )
    combined = [r for items in country_data.values() for r in items]
    overall = stats(combined)
    overall["series"] = len({x.series_id for x in combined})
    overall["unique_economic_periods"] = len(
        {(r.series_id.removeprefix("alfred.").removeprefix("fred."), r.period_start) for r in combined}
    )
    overall["unique_source_rows"] = sum(s["source_rows"] for s in sources.values())
    overall["jobs_planned"] = len(jobs)
    overall["jobs_completed"] = len(included)
    overall["failed_requests"] = sum(s.get("failed_requests", 0) for s in sources.values())
    overall["requests"] = len(ledger)
    overall["response_bytes"] = sum(r.get("bytes", 0) for r in ledger)
    overall["raw_bytes"] = sum(s.get("raw_bytes", 0) for s in sources.values())
    overall["bundle_bytes"] = sum(s.get("bundle_bytes", 0) for s in sources.values())
    overall["bundle_files"] = sum(s.get("bundle_files", 0) for s in sources.values())
    overall["archive_bytes"] = size(state.home)
    overall["archive_files"] = sum(p.is_file() for p in state.home.rglob("*"))
    overall["expected_reference_slots"] = sum(expected.values())
    overall["distinct_alfred_cutoffs"] = len(
        {x.source_release_id for x in combined if x.series_id.startswith("alfred.")}
    )
    overall["future_weo_rows"] = sum(x["partition"] == "future" for x in index)
    overall["empty_jobs"] = sum(j["state"] == "empty" for j in job_index)
    overall["failed_runs"] = sum(s["failed_runs"] for s in sources.values())
    overall["status_counts"] = dict(Counter(r.status for r in combined))
    overall["unsettled_requests"] = sum("bytes" not in r for r in ledger)
    overall["successful_http"] = sum(r.get("http") == 200 for r in ledger)
    overall["raw_files"] = sum(1 for p in state.root.glob("*/*/*/raw/*.bin"))
    overall["unique_raw_payloads"] = len({p.name for p in state.root.glob("*/*/*/raw/*.bin")})
    overall["unique_raw_bytes"] = sum(
        {p.name: p.stat().st_size for p in state.root.glob("*/*/*/raw/*.bin")}.values()
    )
    overall["source_periods_with_values"] = len(
        {(x.series_id, x.period_start) for x in combined if x.status != "missing"}
    )
    overall["planned_ids"] = len(expected)
    overall["missing_by_source"] = {k: v["missing"] for k, v in sources.items()}
    overall["projected_and_estimate_flags"] = dict(
        Counter(x.status for x in combined if x.series_id.startswith("imf."))
    )
    overall["weo_classification"] = dict(Counter(x["partition"] for x in index))
    overall["pilot"] = [
        j["run_id"] for j in job_index if any(k.pilot and k.key == j["job"] for k in jobs)
    ]
    overall["manual_input_bytes"] = sum(
        p.stat().st_size for k in state.cfg.manual.values() if (p := Path("data/manual") / k).is_file()
    )
    return (
        {
            "schema_version": 1,
            "checked_at": now(),
            "campaign": str(state.cfg.archive),
            "overall": overall,
            "sources": sources,
            "failures": failures,
            "coverage": list(metrics.values()),
            "countries": country,
            "gap_counts": dict(Counter(x["reason"] for x in gaps)),
            "run_index": job_index,
            "budgets": state.cfg.model_dump(
                mode="json",
                include={"max_requests", "source_requests", "max_archive_bytes", "max_download_bytes"},
            ),
        },
        gaps,
        index,
    )


def report(cat, state, jobs):
    result, gaps, index = summary(cat, state, jobs)
    target = Path("reports")
    overall = result["overall"]
    text = [
        "# 03 · Historical collection",
        "",
        f"Campaign {state.cfg.archive}. Checked {result['checked_at']} UTC.",
        "",
        (
            f"**{overall['rows']:,} native rows across {overall['series']} series.** "
            f"{overall['non_null']:,} numeric observations and {overall['missing']:,} explicit missing markers. "
            f"{overall['jobs_completed']} of {overall['jobs_planned']} planned jobs reconciled, including empty responses."
        ),
        "",
        "| Source | Series | Source rows | Archived rows | Distinct periods | Missing | Earliest | Latest | Requests | Response B | Raw B | Bundle B |",
        "|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---:|",
    ]
    for src, r in result["sources"].items():
        cols = [src] + [
            r.get(k, 0)
            for k in (
                "series",
                "source_rows",
                "rows",
                "distinct_periods",
                "missing",
                "earliest",
                "latest",
                "requests",
                "response_bytes",
                "raw_bytes",
                "bundle_bytes",
            )
        ]
        text.append("| " + " | ".join(map(str, cols)) + " |")
    text.extend(
        [
            "",
            (
                f"Disk inventory includes {overall['archive_files']:,} files, {overall['archive_bytes']:,} bytes "
                f"including {overall['raw_bytes']:,} B of retained source bodies. "
                f"{overall['requests']} HTTP attempts, {overall['response_bytes']:,} B received, {overall['failed_requests']} unsuccessful attempts. "
                "Counts cover the campaign only. Metadata and login exchanges count towards request budgets. Raw bodies can repeat across validated bundles."
            ),
            "",
            (
                f"Calendar planning grid: {overall['expected_reference_slots']:,} potential slots. Observed: {overall['distinct_periods']:,} source-series periods and "
                f"{overall['unique_economic_periods']:,} periods after matching US current and vintage series. "
                "The grid includes partial publication windows and weekday placeholders, not a claim that those values exist. "
                "Dates describe non-null period starts. Source rows count distinct data queries before filtering, plus selected cells in fixed issues and manual extracts. "
                "No filled values. See [series coverage](03_series_coverage.csv), [country coverage](03_country_coverage.csv) and [gaps](03_gaps.csv)."
            ),
            "",
            (
                f"WEO has {overall['future_weo_rows']} periods beyond {state.cfg.through.year}. "
                "Use the separate [WEO index](03_weo_index.csv) to isolate future label years and staff estimates. "
                "A country cutoff is not an assurance against later historical revision."
            ),
            "",
            (
                f"ALFRED uses {overall['distinct_alfred_cutoffs']} distinct information dates. Counts by snapshot include repeated reference periods. "
                "Release-day probes test availability at the stated cutoff and are not interchangeable with current FRED."
            ),
            "",
            "## Verification and constraints",
            "",
            f"{overall['empty_jobs']} complete jobs returned no observations. There were {overall['failed_runs']} failed run manifests, including superseded attempts. A completed job does not guarantee gap-free coverage.",
            "",
            "Pilot and duplicate checks are documented in the [backfill guide](../docs/BACKFILL.md). The final US snapshot uses the [cutoff amendment](03_cutoff_amendment.csv).",
            "",
            "The [historical WEO index](03_weo_actual.csv) and [future WEO index](03_weo_future.csv) point into immutable edition records. Keep unresolved estimates outside actual-only comparisons. No prior edition file was downloaded.",
            "",
            "The Thursday start in December 1999 belongs to the first Wednesday-ending US bank-credit week in January 2000. The daily series retain provider missing markers. India has separate legacy API responses, fixed quarterly, price and production statements, and manual RBI cells. No linked headline CPI, full NAS history, or automated RBI feed is implied.",
            "",
            "See the [job index](03_run_index.csv), [backfill guide](../docs/BACKFILL.md) and [JSON](03_backfill_summary.json).",
        ]
    )
    notes = target / "03_execution_notes.md"
    proof_path = target / "03_restart_check.json"
    if notes.exists() and proof_path.exists():
        proof = read(proof_path)
        if (
            proof["after"] == proof["before"]
            and proof["after"]["requests"] == overall["requests"]
            and proof["after"]["checkpoints"] == overall["jobs_completed"]
        ):
            text.extend(["", notes.read_text(encoding="utf8").strip()])
    for name, rows in [
        ("series_coverage", result["coverage"]),
        ("country_coverage", result["countries"]),
        ("gaps", gaps),
        ("weo_index", index),
        ("run_index", result["run_index"]),
        ("weo_future", [r for r in index if r["partition"] == "future"]),
        ("weo_actual", [r for r in index if r["partition"] == "published"]),
    ]:
        if rows:
            atomic(target / f"03_{name}.csv", csv_bytes(rows))
    atomic(
        target / "03_backfill_summary.json", (json.dumps(result, indent=2, default=str) + "\n").encode()
    )
    atomic(target / "03_backfill_summary.md", ("\n".join(text) + "\n").encode())
    file = Path("config/series_catalog.yaml")
    original = file.read_text(encoding="utf8").split("\nhistorical_coverage:\n")[0].rstrip()
    overlay = {
        r["series_id"]: {
            k: r[k] for k in ("earliest", "latest", "rows", "distinct_periods", "missing", "cutoffs")
        }
        for r in result["coverage"]
    }
    data = yaml.safe_dump(
        {"historical_coverage": {"campaign": str(state.cfg.archive), "series": overlay}}, sort_keys=False
    )
    atomic(file, (original + "\n" + data).encode("utf8"))
    print(json.dumps(overall))
