"""Merge completed coverage evidence with the frozen readiness decision matrix."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from meridian.backfill.archive import atomic, read, save
from meridian.backfill.plan import csv_bytes
from meridian.ingest.contracts import check, digest, shift_month
from meridian.warehouse.build import verify

from . import extension, india_extension
from .readiness import coverage, eligibility

REPORT = Path("reports/07_data_coverage_decision.json")


def india_panel(kind, rows):
    points = india_extension.history(kind, rows)
    return india_extension.yoy(points)


def stats_for(points, freq):
    return coverage(set(points), set(points), 3 if freq == "Q" else 1)


def review():
    _, snapshot = verify()
    baseline = read(Path("reports/05_model_readiness.json"))
    check(baseline["snapshot_id"] == snapshot["snapshot_id"], "baseline readiness snapshot changed")
    us = read(extension.ROOT / "evaluation.json")
    pilot = read(extension.ROOT / "pilot.json")
    receipts = pilot["inputs"] | us["inputs"]
    for stem, r in receipts.items():
        check(digest((extension.ROOT / (stem + ".bin")).read_bytes()) == r["sha256_read"])
    rows = us["observations"]
    check(len({(r["quarter"], r["month"]) for r in rows}) == len(rows) == 57)
    us_counts = {str(n): sum(r["eligible"] and r["month"] == n for r in rows) for n in (1, 2, 3)}
    check(us_counts == us["summary"]["eligible_by_month"])
    india_rows = [r for k in india_extension.IDS for r in india_extension.read_india(k)]
    stats = india_extension.measure(india_rows)
    gdp = india_panel("gdp", india_rows)
    cpi = india_panel("cpi", india_rows)
    iip = india_panel("iip", india_rows)
    mixed = {q: v for q, v in gdp.items() if shift_month(q, 2) in cpi}
    policy = baseline["policy"]["methods"]
    matrix = []
    cpi_origins = {f"{d['horizon']}M": d for d in stats["india_cpi_forecast"]}
    gdp_origins = {f"M{d['month']}": d for d in stats["india_gdp_nowcast"]}
    count = lambda method: policy[method]["train"] + policy[method]["holdout"]
    for original in baseline["matrix"]:
        r = {
            **original,
            "evidence_extension": "",
            "supplement_usability": "",
            "observed_total_levels": None,
        }
        method = r["method"]
        if r["country"] == "USA" and method == "gdp_nowcast":
            n = int(r["horizon"][-1])
            origins = [x for x in rows if x["month"] == n and x["eligible"]]
            ready = len(origins) >= r["holdout_min"]
            r.update(
                status="READY_VERIFIED" if ready else "CONDITIONAL",
                verified_origins=len(origins),
                last_verified=origins[-1]["cutoff"] if origins else None,
                last_scored_period=origins[-1]["quarter"] if origins else None,
                first_prints=us["summary"]["scored_quarters"],
                release_status="Actual ALFRED month-end snapshots and confirmed BEA first-print targets",
                revision_support="same-cutoff GDP and payroll vintages, 2022Q1 to 2026Q3 evaluation",
                evidence_extension="07_us_vintage_origins.csv",
                supplement_usability="Read-only ALFRED extension",
                reason="At each accepted cutoff, at least 60 prior aligned training quarters and four recent aligned quarters. First-print GDP YoY uses same-release numerator and denominator. Only this prespecified GDP/payroll design qualifies.",
            )
        if r["country"] == "IND" and method in {
            "gdp_nowcast",
            "cpi_forecast",
            "industrial_production",
            "break_gdp",
            "break_cpi",
            "regimes",
        }:
            kind = (
                "cpi"
                if method in {"cpi_forecast", "break_cpi"}
                else "iip"
                if method == "industrial_production"
                else "gdp"
            )
            lengths = stats[kind]["levels"]
            transform = stats[kind]["yoy"]
            sid = india_extension.IDS[kind]
            r.update(
                **transform,
                series_id=sid,
                native_rows=lengths["usable_periods"],
                native_non_null=lengths["usable_periods"],
                native_missing=lengths["missing_slots"],
                native_start=lengths["start"],
                native_end=lengths["end"],
                transform_valid_periods=transform["usable_periods"],
                release_status="Current official API snapshot, local retrieval timestamp",
                revision_support="Historical release chronology unavailable from this input",
                evidence_extension="07_india_evidence.json",
                supplement_usability="Read-only national selection",
                observed_total_levels=lengths["usable_periods"],
            )
            if method == "cpi_forecast":
                evidence = cpi_origins[r["horizon"]]
                r.update(
                    status=evidence["status"],
                    pseudo_origins=evidence["eligible"],
                    last_pseudo=evidence["last_origin"],
                    last_scored_period=evidence["last_target_period"],
                    feasible_horizon=r["horizon"],
                    reason="Official headline link and a hypothetical one-month embargo. No historical release panel. The current basket alone has insufficient history. Report the base transition separately.",
                )
            elif method == "gdp_nowcast":
                n = int(r["horizon"][-1])
                pair = {q: v for q, v in gdp.items() if shift_month(q, n - 2) in iip}
                r.update(
                    **coverage(set(gdp), set(pair), 3),
                    reason=f"{gdp_origins[r['horizon']]['aligned_quarters']} GDP/IIP overlaps before historical timing constraints. Minimum is 60 prior quarters plus 12 holdouts.",
                )
            elif method == "break_cpi":
                pre = {p: x for p, x in cpi.items() if p < date(2025, 1, 1)}
                endpoints = eligibility(pre, {}, method, 0, policy[method])
                r.update(
                    status="CONDITIONAL",
                    **stats_for(pre, "M"),
                    pseudo_origins=len(endpoints),
                    last_pseudo=endpoints[-1][0] if endpoints else None,
                    last_scored_period=endpoints[-1][1] if endpoints else None,
                    reason="The linked pre-2025 regime supports descriptive break screening with latest revisions. Treat the 2025 basket change as a documented methodology break. Current basket alone is too short.",
                )
            elif method == "regimes":
                r.update(
                    **stats_for(mixed, "Q"),
                    reason=f"{len(mixed)} quarterly overlaps before release timing. Policy requires {count(method)} target quarters.",
                )
            else:
                r.update(
                    reason=f"{transform['usable_periods']} usable changes. Policy requires at least {count(method)} prior plus holdout periods."
                )
        matrix.append(r)
    check(len(matrix) == 190)
    result = {
        "snapshot_id": snapshot["snapshot_id"],
        "us": {
            "eligible_by_month": us_counts,
            "quarters": us["summary"]["quarters"],
            "first_print_quarters": us["summary"]["scored_quarters"],
            "live_requests": len(receipts),
            "response_bytes": sum(r["bytes_read"] for r in receipts.values()),
            "optional_at_eligible_cutoffs": {
                str(n): {
                    k: sum(row["eligible"] and row["month"] == n and row[k] for row in rows)
                    for k in ("indpro_available", "retail_available")
                }
                for n in (1, 2, 3)
            },
        },
        "india": stats,
        "status_counts": dict(Counter(r["status"] for r in matrix)),
        "matrix": matrix,
        "decision": "Data support a narrow verified US GDP nowcast evaluation and labelled latest-revised India headline CPI benchmarks. India GDP and IIP are below thresholds.",
        "input_manifests": {
            p.as_posix(): digest(p.read_bytes())
            for p in (
                extension.ROOT / "evaluation.json",
                extension.ROOT / "pilot.json",
                india_extension.ROOT / "selected.json",
                Path("reports/05_model_readiness.json"),
            )
        },
    }
    save(REPORT, result)
    atomic(
        REPORT.with_suffix(".csv"),
        csv_bytes([{**row, "segments": json.dumps(row["segments"], default=str)} for row in matrix]),
    )
    return {k: result[k] for k in ("us", "status_counts", "decision")}


if __name__ == "__main__":
    print(json.dumps(review(), default=str))
