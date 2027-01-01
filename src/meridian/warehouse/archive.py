"""Offline reconciliation of the selected campaign and all its immutable attempts."""

import csv
import json
from collections import Counter
from io import StringIO
from pathlib import Path

import yaml

from meridian.ingest.contracts import check, digest
from meridian.ingest.registry import Catalogue
from meridian.ingest.storage import inspect_run

INPUTS = (
    "config/warehouse.yaml",
    "config/series_catalog.yaml",
    "config/ingestion.yaml",
    "config/backfill.yaml",
    "reports/audit_evidence.json",
    "reports/03_run_index.csv",
    "reports/03_backfill_summary.json",
    "reports/03_gaps.csv",
    "reports/03_weo_index.csv",
    "reports/03_backfill_plan.csv",
    "reports/03_cutoff_amendment.csv",
)


def fingerprint(root):
    """Hash content, never paths relative to a user profile or current wall-clock time."""
    inputs = {p: digest(Path(p).read_bytes()) for p in INPUTS}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "writer.lock":
            check(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()))
            inputs[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return inputs


def read_csv(path):
    with open(path, encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def raw_map(receipt, reg, body):
    """Independent native label/value extraction for the retained response formats."""
    if reg.source == "oecd":
        for x in csv.DictReader(StringIO(body.decode("utf-8-sig"))):
            if x["REF_AREA"] == reg.country_iso3:
                yield x["TIME_PERIOD"], x["OBS_VALUE"]
        return
    doc = json.loads(body, parse_float=str)
    if reg.source in {"fred", "alfred"}:
        for x in doc["observations"]:
            yield x["date"], x["value"]
    elif reg.source == "wdi":
        for x in doc[1]:
            if (
                x["countryiso3code"] == reg.country_iso3
                and x["indicator"]["id"] == reg.provider_series_id
            ):
                yield x["date"], None if x["value"] is None else str(x["value"])
    elif reg.source == "imf":
        d = doc["data"]
        structure = d["structures"][0]
        dims = structure["dimensions"]
        years = dims["observation"][0]["values"]
        for key, series in d["dataSets"][0]["series"].items():
            names = [
                dim["values"][int(pos)]["id"]
                for dim, pos in zip(dims["series"], key.split(":"), strict=True)
            ]
            check(".".join(names) == reg.provider_series_id)
            for i, values in series["observations"].items():
                yield years[int(i)]["value"], None if values[0] is None else str(values[0])


def reconcile_raw(folder, manifest, registry, rows):
    raw_labels = Counter()
    has_data = False
    for entry in manifest.retrievals:
        if entry.role != "data" or not entry.stored:
            continue
        has_data = True
        body = (folder / "raw" / (entry.raw_payload_id + ".bin")).read_bytes()
        for label, value in raw_map(entry, registry, body):
            if (
                registry.source == "imf"
                and not manifest.query.start.year <= int(label) <= manifest.query.end.year
            ):
                continue
            raw_labels[entry.raw_payload_id, label, value] += 1
    if has_data:
        actual = Counter((o.raw_payload_id, o.period_label_native, o.value_native) for o in rows)
        check(raw_labels == actual, "native and raw records disagree")
        return len(rows)
    return 0


class Inputs:
    def __init__(self):
        self.rules = yaml.safe_load(Path("config/warehouse.yaml").read_text(encoding="utf8"))
        check(self.rules["version"] == 1)
        self.root = Path("data/backfill") / self.rules["campaign"]
        self.catalogue = Catalogue()
        self.summary = json.loads(Path("reports/03_backfill_summary.json").read_bytes())
        check(self.summary["campaign"] == self.root.name)
        self.selected = {r["run_id"]: r for r in read_csv("reports/03_run_index.csv")}
        self.weo = {(x["run_id"], x["period"]): x for x in read_csv("reports/03_weo_index.csv")}
        self.raw_counts = Counter()
        self.rows = Counter()
        self.gaps = read_csv("reports/03_gaps.csv")

    def load(self, tables):
        check(self.root.is_dir() and self.selected, "empty input archive")
        events = {x.stem: json.loads(x.read_bytes()) for x in (self.root / "events").glob("*.json")}
        checkpoints = {
            x.stem: json.loads(x.read_bytes()) for x in (self.root / "checkpoints").glob("*.json")
        }
        check(set(checkpoints) == {x["job"] for x in self.selected.values()})
        observed = set()
        for path in sorted(self.root.glob("runs/*/*/*/manifest.json")):
            folder = path.parent
            manifest, reg, rows = inspect_run(folder)
            rid = manifest.run_id
            ev = events[rid]
            checksum = digest(path.read_bytes())
            check(rid == folder.name and rid not in observed and ev["manifest_sha256"] == checksum)
            check(
                ev["state"] == manifest.state
                and ev["records"] == len(rows)
                and ev["query"] == manifest.query.model_dump(mode="json")
                and ev["path"] == folder.relative_to(self.root).as_posix()
            )
            observed.add(rid)
            selected = rid in self.selected
            if selected:
                entry = self.selected[rid]
                check(
                    entry["sha256"] == checksum
                    and entry["path"] == ev["path"]
                    and entry["job"] == ev["job"]
                    and entry["series_id"] == reg.series_id
                    and int(entry["records"]) == len(rows)
                    and entry["state"] == manifest.state
                    and checkpoints[entry["job"]] == ev
                    and manifest.state != "failed"
                    and not manifest.truncated
                )
                if reg.source == "imf":
                    for obs in rows:
                        key = rid, obs.period_label_native
                        entry_weo = self.weo.pop(key)
                        check(
                            entry_weo["series_id"] == obs.series_id
                            and entry_weo["release"] == obs.source_release_id
                            and entry_weo["status"] == obs.status
                            and entry_weo["cutoff"] == (obs.attributes.get("latest_actual") or "")
                            and (entry_weo["partition"] == "future")
                            == (obs.period_start.year > int(self.root.name[:4])),
                            "WEO release or target mismatch",
                        )
                self.raw_counts[reg.source] += reconcile_raw(folder, manifest, reg, rows)
                self.rows[reg.series_id] += len(rows)
            tables["ingestion_runs"].append(
                {
                    "run_id": rid,
                    "source": reg.source,
                    "series_id": reg.series_id,
                    "state": manifest.state,
                    "selected": selected,
                    "started_at": manifest.started_at,
                    "completed_at": manifest.completed_at,
                    "requested_start": manifest.query.start,
                    "requested_end": manifest.query.end,
                    "as_of": manifest.query.as_of,
                    "records": len(rows),
                    "manifest_path": path.relative_to(self.root).as_posix(),
                    "manifest_hash": checksum,
                    "schema_version": manifest.schema_version,
                    "error_code": manifest.error.code if manifest.error else None,
                    "payload_count": len(manifest.retrievals),
                }
            )
            for i, t in enumerate(manifest.retrievals):
                tables["retrievals"].append(
                    dict(
                        run_id=rid,
                        ordinal=i,
                        **t.model_dump(exclude={"source", "schema_version", "media"}),
                    )
                )
            if selected and rows:
                yield manifest, reg, rows
        check(observed == set(events) and set(self.selected) <= observed)
        check(not self.weo, "orphan WEO index entries")
        check(len(self.selected) == self.summary["overall"]["jobs_completed"])
        check(self.rows == {r["series_id"]: r["rows"] for r in self.summary["coverage"]})
        check(sum(self.rows.values()) == self.summary["overall"]["rows"])
