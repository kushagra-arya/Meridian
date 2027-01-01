"""Offline validation and deterministic CSV export for a reviewed YAML draft."""
import csv
import json
import re
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import yaml

from .audit import COUNTRIES, RECEIPTS
from .http import MOSPI_LOGIN, redact

CATALOGUE = Path("config/series_catalog.yaml")
CSV = Path("reports/source_feasibility.csv")
FIELDS = ["canonical_indicator_id", "country_iso3", "provider", "provider_series_id_or_query", "provider_dataset", "frequency", "source_unit", "canonical_unit", "seasonal_adjustment", "price_basis", "base_year", "transformation", "country_or_calendar_convention", "earliest_date", "latest_date", "expected_release_frequency", "vintage_support", "verified_release_metadata", "auth_required", "source_url", "license_or_usage_notes", "status", "evidence", "priority", "model_or_analysis_usage", "observation_kind", "sample_records", "receipt_id", "receipt_series", "notes", "additional_receipt"]
STATUSES = {"verified", "metadata_only", "credential_required", "manual_download", "restricted", "unavailable", "untested", "insufficient_history"}
RESULTS = {"sample", "empty", "http_error", "transport_error", "metadata", "api_error", "size_cap", "schema_error", "html", "unexpected_html", "workbook_header", "reviewed_table", "document", "needs_review"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_receipt(row):
    required = {"id", "url", "method", "retrieved_utc", "elapsed_ms", "http", "bytes_read", "result"}
    require(required <= row.keys(), "incomplete request evidence")
    name = row["id"]
    login = row["method"] == "POST" and name == "mospi_login" and row["url"] == MOSPI_LOGIN
    require((row["method"] == "GET" or login) and row["url"].startswith("https://"), name)
    require(redact(row["url"]) == row["url"], "credential in request evidence")
    require(datetime.fromisoformat(row["retrieved_utc"]).utcoffset() == timedelta(0), "use UTC")
    require(row["result"] in RESULTS or (login and row["result"] == "authenticated"), name)
    for field in ("bytes_read", "elapsed_ms"):
        require(type(row[field]) is int and row[field] >= 0, field)
    if row["result"] == "transport_error":
        return
    require(type(row["http"]) is int and 100 <= row["http"] <= 599, "invalid HTTP status")
    if login:
        require(row.keys() <= required | {"media", "declared_bytes", "server_date"}, "unsafe login fields")
        require(row["result"] != "authenticated" or row["http"] == 200, name)
        return
    require(bool(re.fullmatch("[0-9a-f]{64}", row["sha256_read"])), "missing response fingerprint")
    if row["result"] in {"sample", "reviewed_table"}:
        require(row["http"] == 200 and row["bytes_read"] > 0 and row.get("fields"), name)
        periods = [p for group in row["coverage"].values() for p in group]
        require(periods and len(periods) == row["records"], "wrong sample count")
        require((min(periods), max(periods)) == (row["first"], row["last"]), "wrong sample range")
        for periods in row["coverage"].values():
            require(periods == sorted(set(periods)), "duplicate or unordered periods")
    if row["result"] in {"empty", "api_error", "http_error"}:
        require(not row.get("records"), "records on failed request")


def validate_catalogue(config, receipts):
    require(config.get("version") == 1 and config.get("series"), "empty or unsupported draft")
    seen = set()
    for item in config["series"]:
        require(set(item) == set(FIELDS), "incorrect mapping fields")
        identity = tuple(item[k] for k in ("provider", "provider_dataset", "country_iso3",
                                            "provider_series_id_or_query"))
        require(identity not in seen, "duplicate provider mapping")
        seen.add(identity)
        require(item["country_iso3"] in COUNTRIES and item["priority"] in {"P1", "P2", "P3"}, "scope")
        require(item["status"] in STATUSES and item["evidence"], "status or evidence")
        require(item["source_url"].startswith("https://") and
                redact(item["source_url"]) == item["source_url"], "invalid or unsafe source URL")
        require(all(item[k] for k in ("canonical_indicator_id", "provider", "frequency",
                "source_unit", "canonical_unit", "auth_required", "license_or_usage_notes")), "blank field")
        primary, label = item["receipt_id"], item["receipt_series"]
        if primary:
            require(primary in receipts and receipts[primary]["url"] == item["source_url"], "receipt URL")
        if item["status"] != "verified":
            require(not any(item[k] for k in ("earliest_date", "latest_date", "sample_records")),
                    "unverified coverage")
            continue
        require(primary in receipts, "verified mapping needs evidence")
        proof = receipts[primary]
        require(proof["http"] == 200 and proof["result"] in {"sample", "reviewed_table"}, "no data")
        if item["provider"] in {"FRED", "ALFRED"}:
            require(label == proof.get("series_id") == item["provider_series_id_or_query"],
                    "US series mismatch")
            if item["provider"] == "ALFRED":
                require(proof.get("as_of") and proof["last"] <= proof["as_of"],
                        "missing or inconsistent as-of evidence")
            else:
                require("as_of" not in proof, "as-of sample used as current")
        if item["frequency"] == "basket":
            require(item["provider_series_id_or_query"].split()[-1] in proof["combined_weights_pct"]
                    and proof.get("weights_page"), "missing expenditure weight")
            continue
        periods = set(proof["coverage"].get(label, []))
        require(periods, "no matching observations")
        if item["provider"] in {"World Bank", "IMF", "OECD"}:
            require(label.split("/")[0] == item["country_iso3"], "country mismatch")
            if item["provider"] != "OECD":
                require(label.split("/")[1] in item["provider_series_id_or_query"], "indicator mismatch")
        if item["additional_receipt"]:
            other = receipts[item["additional_receipt"]]
            require(other["result"] in {"sample", "reviewed_table"}, "bad supplementary evidence")
            periods.update(other["coverage"].get(label, []))
        require((min(periods), max(periods), len(periods)) ==
                (item["earliest_date"], item["latest_date"], item["sample_records"]), "unsupported dates")
    return config["series"]


def checked():
    ledger = json.loads(RECEIPTS.read_text(encoding="utf-8"))
    for row in ledger:
        validate_receipt(row)
    index = {r["id"]: r for r in ledger}
    require(len(index) == len(ledger), "duplicate receipt")
    return validate_catalogue(yaml.safe_load(CATALOGUE.read_text(encoding="utf-8")), index)


def csv_content(rows):
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
