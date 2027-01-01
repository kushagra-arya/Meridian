"""No download, model fit or forecast. Emit reproducible evidence at the frozen review date."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from meridian.audit import COUNTRIES
from meridian.backfill.archive import atomic, save
from meridian.backfill.plan import csv_bytes
from meridian.ingest.contracts import check, digest
from meridian.warehouse.build import resolve

from .access import POLICY, open_history
from .eda import describe
from .journal import ROOT, sync
from .readiness import audit_methods, comparisons

REPORTS = Path("reports")
SID = "alfred.USA.real_gdp"


def proof(h):
    ref = date(2026, 7, 1)

    def gdp(points):
        return [p for p in points if p.period_start == ref]

    check(not gdp(h.as_of("2026-10-28", SID)))
    evidence = []
    for day in ("2026-10-29", "2026-11-30", "2026-12-26"):
        (point,) = gdp(h.as_of(day, SID))
        evidence.append(
            {
                "as_of": day,
                "period": point.period_label_native,
                "value": point.value,
                "unit": point.canonical_unit,
                "run_id": point.run_id,
                "payload": point.raw_payload_id,
                "last_series_vintage": json.loads(point.attributes_json)[
                    "latest_vintage_on_or_before_cutoff"
                ],
            }
        )
    (initial,) = gdp(h.initial_release(SID))
    check(initial.value == evidence[0]["value"] != evidence[-1]["value"], "real revision example failed")
    check(evidence[-1]["value"] == gdp(h.latest(SID))[0].value)
    # These are the confirmed release-day probes, not a general first-vintage inference.
    check(len(h.initial_release()) == 4)
    early = h.as_of("2020-09-30", "fred.USA.real_gdp")
    proxy = h.pseudo_real_time("2020-09-30", "fred.USA.real_gdp")["points"]
    check(not early and proxy and proxy[-1].period_end == date(2020, 6, 30))
    edition = "2026-10-13T02:00:00+00:00"
    check(not h.as_of("2026-10-13T01:59:59Z", lane="projections"))
    published = h.as_of(edition, lane="projections")
    check(published and all(p.source == "imf" for p in published))
    counts = []
    for day in ("2026-07-31", "2026-10-12", "2026-10-13", "2026-12-26", h.policy["review_date"]):
        lanes = {lane: h.as_of(day, lane=lane) for lane in ("observed", "estimates", "projections")}
        check(
            all(
                p.lane == "observed"
                and p.period_end <= date.fromisoformat(day)
                and p.status in ("published", "provisional")
                for p in lanes["observed"]
            )
        )
        check(
            len({p.observation_id for rows in lanes.values() for p in rows})
            == sum(map(len, lanes.values()))
        )
        counts.append({"cutoff": day, **{key: len(items) for key, items in lanes.items()}})
    return {
        "revision": evidence,
        "strict_checks": counts,
        "initial_records": len(h.initial_release()),
        "revision_counts": dict(Counter(r["series_id"] for r in h.revisions())),
        "outlook_at_publication": len(published),
        "earlier_strict_fred": len(early),
        "pseudo_cutoff": "2020-09-30",
        "pseudo_last_end": proxy[-1].period_end,
        "pseudo_rows": len(proxy),
    }


def write_csv(name, rows):
    atomic(REPORTS / f"05_{name}.csv", csv_bytes(rows))


def overview(h, matrix, checks, common, snapshots, weights, panels):
    tallies = Counter(r["status"] for r in matrix)
    changes = sum(checks["revision_counts"].values())
    lines = [
        "# 05 · Model readiness and information dates",
        "",
        f"Review date **{h.policy['review_date']}**. Verified snapshot `{h.meta['snapshot_id']}`.",
        "",
        (
            "**No forecasting method has enough verified rolling origins.** "
            "The US supports latest-revised feasibility exercises with an explicit one-month reporting assumption. "
            "India's target histories remain insufficient. Direct international comparisons are limited to reported labels and edition-specific outlook display."
        ),
        "",
        f"The [matrix](05_model_readiness.csv) contains {len(matrix)} decisions covering ten economies. "
        "Counts are by method and horizon, not independent experiments. "
        + ", ".join(f"{s} {n}" for s, n in sorted(tallies.items()))
        + ". "
        "READY_VERIFIED applies only to the two descriptive tasks in each country. No fitting or forecast generation was performed.",
        "",
        "## What was known",
        "",
        (
            "The archive includes three GDP advance levels and one November headline CPI release-day level. "
            "For Q3 2026 US GDP, the [BEA schedule](https://www.bea.gov/news/schedule/full) identifies Oct 29 as the advance date. "
            "The strict query returns no Q3 value on Oct 28. It then returns the following observed ALFRED levels, in billions of chained 2017 USD at a seasonally adjusted annual rate."
        ),
        "",
        "| Information cutoff | Last provider vintage in response | Q3 GDP |",
        "|---|---|---:|",
    ]
    for x in checks["revision"]:
        lines.append(f"| {x['as_of']} | {x['last_series_vintage']} | {x['value']:,.3f} |")
    lines += [
        "",
        (
            f"[Evidence](05_asof_checks.json) records {changes} observed differences across archived cuts. "
            "These are changes between sampled values, not a count of every provider revision. "
            "No local latest-revised US GDP values were verifiable on 2020-09-30. "
            f"The separate pseudo path exposes {checks['pseudo_rows']} current-history quarters through {checks['pseudo_last_end']} using the reporting assumption."
        ),
        "",
        "| Cutoff | Strict observations | Estimates | External outlook |",
        "|---|---:|---:|---:|",
    ]
    for x in checks["strict_checks"]:
        lines.append(f"| {x['cutoff']} | {x['observed']:,} | {x['estimates']} | {x['projections']} |")
    lines += [
        "",
        (
            "Counts are non-null, by provider and period. Observations include identified provisional releases. "
            "The Dec 27 increase is driven by first local retrieval, not a retroactive history of releases. "
            "FRED and ALFRED can refer to the same economic period. Select one route per analysis."
        ),
        "",
        "## US evaluation windows",
        "",
        "| Method | Horizon | Usable periods | Longest run | Pseudo origins | Last origin | Last target starts | Decision |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]
    for r in matrix:
        if r["country"] == "USA" and r["train_min"] is not None:
            lines.append(
                f"| {r['method']} | {r['horizon']} | {r['usable_periods']} | {r['longest_segment']} | "
                f"{r['pseudo_origins']} | {r['last_pseudo'] or '—'} | {r['last_scored_period'] or '—'} | {r['status']} |"
            )
    lines += [
        "",
        (
            "The same GDP quarter can appear in M1, M2 and M3. The first M1 lacks a lagged payroll YoY pair. Each row counts a separate information window, "
            "so the counts must not be added to inflate effective history. The six [panel cutoffs](05_gdp_information_sets.csv) "
            "contain only 10–11 prior same-cutoff growth quarters. Q3 has a later advance level but no matching year-earlier denominator "
            "at the advance cutoff. Q4 has no scored advance print here. "
            "Monthly CPI and unemployment lack October 2025. CPI YoY also loses October 2026. "
            "The required 12 recent consecutive inputs explain the earlier last eligible origins for these targets. "
            "Conditional scenario dates are diagnostic alignments only."
        ),
        "",
        "## India and comparison countries",
        "",
        "| India method | Original non-null | Valid target transform | Aligned usable | Longest run | Decision |",
        "|---|---:|---:|---:|---:|---|",
    ]
    printed = set()
    for r in matrix:
        if r["country"] != "IND" or r["method"] in printed or r["train_min"] is None:
            continue
        printed.add(r["method"])
        lines.append(
            f"| {r['method']} | {r['native_non_null']} | {r['transform_valid_periods']} | "
            f"{r['usable_periods']} | {r['longest_segment']} | {r['status']} |"
        )
    lines += [
        "",
        "India has six Q1/Q2 GDP levels across three fiscal years. Four YoY observations form two two-quarter runs. "
        "The approved food CPI and mining histories cannot stand in for headline CPI or total production. "
        "The current-base headline has only two nonadjacent months. "
        "Three Indian divisions cover "
        + ", ".join(f"{w['share']:.3f}% in {w['reference_period']}" for w in weights)
        + ". The remaining basket cannot be inferred. US food and energy lack a complete dated importance panel. "
        "Component indices can be described separately. Exact contributions are blocked for both.",
        "",
        (
            "The other eight countries have annual comparison data and monthly OECD leading indicators, without an audited national "
            "quarterly GDP, monthly headline CPI, industrial production or unemployment target. They are blocked for those methods."
        ),
        "",
        (
            f"All eight WDI measures have a common non-empty annual label in {len(common)} years "
            f"({common[0].year}–{common[-1].year}). Interpret them as provider labels, not synchronized national periods. "
            "WDI contains modelled estimates. The October 2026 WEO release has explicit 2026 and 2027 GDP projections, including "
            "India's April–March fiscal periods. Only one edition exists. No historical forecast accuracy or direct quarterly comparison is supported."
        ),
        "",
        "## Decision and scope",
        "",
        (
            "No approval is needed to reproduce the audit. Expanding the ALFRED panel, acquiring Indian linked histories, "
            "adding component weights or importing older WEO editions requires a separate collection decision. "
            "Approving pseudo-real-time exercises would authorize only a latest-revised benchmark under stated assumptions. "
            "No modelling or schedule was started."
        ),
        "",
        (
            "See [minimums, dependencies and baselines](../docs/POINT_IN_TIME.md), [EDA](05_eda.md), "
            "[machine-readable evidence](05_model_readiness.json), [candidate origins](05_origins.csv), "
            "[coverage by vintage](05_coverage_by_vintage.csv) and [verified manifest](05_verified_manifest.json)."
        ),
    ]
    atomic(REPORTS / "05_model_readiness.md", ("\n".join(lines) + "\n").encode())


def audit():
    h = open_history()
    created = sync(h)
    h = h.through(h.policy["review_date"])
    checks = proof(h)
    matrix, origins, snapshots = audit_methods(h, COUNTRIES)
    descriptive, common = comparisons(h, COUNTRIES)
    matrix += descriptive
    for row in matrix:
        key = row["method"]
        if key in ("gdp_nowcast", "scenarios") and row["country"] == "IND":
            key += "_india"
        row.update(h.policy["design"][key])
    check(len(matrix) == len({(r["country"], r["method"], r["horizon"]) for r in matrix}))
    weights, panels = describe(h, REPORTS)
    write_csv(
        "model_readiness",
        [{**row, "segments": json.dumps(row["segments"], default=str)} for row in matrix],
    )
    write_csv("origins", origins)
    write_csv("gdp_information_sets", snapshots)
    write_csv("coverage_by_vintage", h.coverage_by_vintage())
    save(
        REPORTS / "05_model_readiness.json",
        {
            "snapshot_id": h.meta["snapshot_id"],
            "policy": h.policy,
            "matrix": matrix,
            "common_years": common,
            "gdp_information_sets": snapshots,
            "weight_evidence": weights,
            "panels": panels,
        },
    )
    save(REPORTS / "05_asof_checks.json", checks)
    overview(h, matrix, checks, common, snapshots, weights, panels)
    path, meta = resolve()
    check(meta == h.meta)
    save(
        REPORTS / "05_verified_manifest.json",
        {
            "snapshot_id": meta["snapshot_id"],
            "verified": True,
            "input_hash": meta["version"]["input_hash"],
            "warehouse_manifest": digest((path / "manifest.json").read_bytes()),
            "catalog_hash": digest((path / "meridian.duckdb").read_bytes()),
            "tables": meta["tables"],
            "views": meta["view_counts"],
            "policy_hash": digest(POLICY.read_bytes()),
            "local_input_manifests": {
                p.parent.name: digest(p.read_bytes())
                for p in sorted(Path("data/ingest").glob("*/*/*/manifest.json"))
            },
            "journal_entries": {
                p.stem: digest(p.read_bytes()) for p in sorted(ROOT.glob("changes/*.json"))
            },
            "source_hashes": {
                p.name: digest(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))
            },
            "review_date": h.policy["review_date"],
            "evidence_files": {
                p.name: digest(p.read_bytes())
                for p in REPORTS.glob("05_*")
                if p.name != "05_verified_manifest.json"
            },
        },
    )
    return {
        "snapshot": h.meta["snapshot_id"],
        "decisions": dict(Counter(r["status"] for r in matrix)),
        "changes": checks["revision_counts"],
        "new_journal_events": created,
        "verified_initial_levels": checks["initial_records"],
    }


def verify_audit():
    from meridian.warehouse.build import verify

    folder, meta = verify()
    proof = json.loads((REPORTS / "05_verified_manifest.json").read_bytes())
    check(proof["snapshot_id"] == meta["snapshot_id"] and proof["verified"])
    check(proof["policy_hash"] == digest(POLICY.read_bytes()))
    check(proof["warehouse_manifest"] == digest((folder / "manifest.json").read_bytes()))
    check(proof["catalog_hash"] == digest((folder / "meridian.duckdb").read_bytes()))
    for name, checksum in proof["evidence_files"].items():
        check(Path(name).name == name and digest((REPORTS / name).read_bytes()) == checksum)
    for section, pattern, base in [
        ("source_hashes", "*.py", Path(__file__).parent),
        ("journal_entries", "changes/*.json", ROOT),
        ("local_input_manifests", "*/*/*/manifest.json", Path("data/ingest")),
    ]:
        actual = {
            p.name
            if section == "source_hashes"
            else p.parent.name
            if section == "local_input_manifests"
            else p.stem: digest(p.read_bytes())
            for p in base.glob(pattern)
        }
        check(proof[section] == actual, "evidence changed, rerun audit")
    return {"verified": True, "snapshot_id": meta["snapshot_id"], "reports": len(proof["evidence_files"])}
