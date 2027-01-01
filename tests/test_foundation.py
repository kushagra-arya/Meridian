import copy
import json
import unittest
from pathlib import Path

import yaml

from meridian.audit import COUNTRIES, IMF, RECEIPTS, WDI, probes
from meridian.catalogue import (
    CATALOGUE,
    CSV,
    csv_content,
    validate_catalogue,
    validate_receipt,
)
from meridian.http import get, redact


class FoundationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = json.loads(RECEIPTS.read_text(encoding="utf8"))
        cls.receipts = {row["id"]: row for row in cls.ledger}
        cls.config = yaml.safe_load(CATALOGUE.read_text(encoding="utf8"))

    def test_export_and_evidence(self):
        self.assertEqual(len(self.ledger), len(self.receipts))
        for row in self.ledger:
            validate_receipt(row)
        rows = validate_catalogue(self.config, self.receipts)
        self.assertEqual(csv_content(rows), CSV.read_text(encoding="utf8"))

    def test_complete_global_mappings(self):
        for provider, codes in [("World Bank", WDI), ("IMF", IMF)]:
            for country in COUNTRIES:
                found = {r["receipt_series"] for r in self.config["series"]
                         if r["provider"] == provider and r["country_iso3"] == country}
                self.assertEqual(found, {country + "/" + code for code in codes})

    def test_bad_config(self):
        for key, bad in [("status", "assumed"), ("country_iso3", "US"),
                         ("earliest_date", None), ("sample_records", -1)]:
            row = dict(self.config["series"][0], **{key: bad})
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_catalogue({"version": 1, "series": [row]}, self.receipts)

    def test_no_duplicate_mappings(self):
        row = self.config["series"][0]
        with self.assertRaises(ValueError):
            validate_catalogue({"version": 1, "series": [row, row]}, self.receipts)

    def test_metadata_alone_cannot_verify_observations(self):
        row = next(r for r in self.config["series"] if r["status"] == "metadata_only")
        with self.assertRaises(ValueError):
            validate_catalogue({"version": 1, "series": [dict(row, status="verified")]}, self.receipts)

    def test_receipt_counts_and_dates(self):
        for key, value in [("records", 0), ("http", 403),
                           ("retrieved_utc", "2026-01-01T00:00:00")]:
            row = copy.deepcopy(self.receipts["wdi"])
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_receipt(row)
        self.assertEqual(self.receipts["mospi_cpi"]["result"], "empty")
        self.assertEqual(self.receipts["rbi_file"]["result"], "unexpected_html")

    def test_secrets(self):
        marker = "test-secret"
        message = f"?api_key={marker}&token={marker} Authorization: Bearer {marker}"
        self.assertNotIn(marker, redact(message))
        self.assertNotIn(marker, redact("unstructured " + marker, marker))
        url = redact("https://example.org?api_key=" + marker)
        self.assertEqual(json.loads(redact(json.dumps({"url": url})))["url"], url)
        with self.assertRaises(ValueError):
            validate_receipt(dict(self.receipts["wdi"], url="https://example.org/?API_KEY=" + marker))

    def test_credential_gate(self):
        self.assertEqual(list(probes("fred", "")), [])
        self.assertEqual(list(probes("us", "")), [])
        for _, url, key in probes("all", "test-only"):
            self.assertNotIn("test-only", url)
            self.assertEqual(bool(key), url.startswith("https://api.stlouisfed.org/"))
            self.assertNotIn("10.24.", url)
            self.assertNotIn("downloadformat", url)

    def test_mospi_access_evidence(self):
        evidence = json.loads(Path("reports/mospi_access.json").read_text(encoding="utf8"))
        previous = {}
        for number, name in enumerate(("page_one", "page_two"), 1):
            login, *data = evidence[name]
            validate_receipt(login)
            self.assertEqual(login["result"], "authenticated")
            self.assertEqual(len(data), 2)
            for row in data:
                validate_receipt(row)
                self.assertEqual(row["page"]["page"], number)
                self.assertEqual(row["first"], "2024-01")
                self.assertEqual(row["last"], "2024-01")
                key = row["url"].split("?")[0]
                if number == 2:
                    self.assertTrue(previous[key].isdisjoint(row["coverage"]))
                previous[key] = set(row["coverage"])

    def test_mospi_credentials_stay_on_approved_routes(self):
        for url in ("https://example.org/api/cpi/getCPIIndex", "https://api.mospi.gov.in/",
                    "http://api.mospi.gov.in/api/cpi/getCPIIndex"):
            with self.assertRaises(ValueError):
                get("test", url, token="test-only")

    def test_us_probes_are_bounded(self):
        checks = list(probes("us", "test-only"))
        self.assertEqual(60, len(checks))
        for name, url, key in checks:
            self.assertEqual(key, "test-only")
            self.assertNotIn(key, url)
            self.assertTrue(url.startswith("https://api.stlouisfed.org/fred/series"))
            route, code = name.split(":")
            self.assertIn("series_id=" + code + "&", url)
            if route != "fred_meta":
                self.assertIn("limit=2&", url)
            if route == "alfred_asof":
                self.assertIn("realtime_start=2024-06-30&realtime_end=2024-06-30", url)

    def test_country_matrices(self):
        report = Path("reports/01_source_audit.md").read_text(encoding="utf8").splitlines()
        for iso in COUNTRIES:
            wdi = []
            for code in WDI:
                key = iso + "/" + code
                early = self.receipts["wdi_early"]["coverage"].get(key)
                latest = self.receipts["wdi"]["coverage"][key][-1]
                wdi.append((early[0][-2:] if early else "M") + ("/V" if latest == "2025" else "/P"))
            weo = []
            for code in IMF:
                key = iso + "/" + code
                first = self.receipts["weo_first"]["coverage"][key][0]
                cutoff = any(r.get("LATEST_ACTUAL_ANNUAL_DATA") and key in r["coverage"]
                             for r in self.ledger)
                weo.append(first + ("/V" if cutoff else "/P"))
            self.assertIn(iso, self.receipts["oecd_cli"]["coverage"])
            for cells in (wdi, weo + ["V"]):
                self.assertIn("| " + " | ".join([iso, *cells]) + " |", report)


if __name__ == "__main__":
    unittest.main()
