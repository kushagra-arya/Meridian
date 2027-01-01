"""Pure fixtures and read-only integration checks for the approved expansion."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase, skipUnless

from meridian.pit.extension import decode, growth, metalook, read_us_panel
from meridian.pit.india_extension import history, read_india, record


class ExtensionValidation(TestCase):
    def test_completed_calendar_intervals_and_vintage(self):
        cutoff = date(2024, 3, 30)
        doc = {
            "realtime_start": str(cutoff),
            "realtime_end": str(cutoff),
            "output_type": 2,
            "offset": 0,
            "units": "lin",
            "count": 2,
            "order_by": "observation_date",
            "sort_order": "asc",
            "observations": [
                {"date": "2023-10-01", "GDPC1_20240330": "100"},
                {"date": "2024-01-01", "GDPC1_20240330": "110"},
            ],
        }
        result = decode(doc, [cutoff], "GDPC1", date(2023, 1, 1))
        self.assertEqual(result[cutoff], {date(2023, 10, 1): Decimal(100)})
        doc["observations"][0]["GDPC1_20240401"] = "200"
        with self.assertRaises(ValueError):
            decode(doc, [cutoff], "GDPC1", date(2023, 1, 1))

    def test_reference_year_is_observed(self):
        common = {"id": "GDPC1", "frequency_short": "Q", "seasonal_adjustment_short": "SAAR"}
        rows = [
            dict(
                common,
                realtime_start="2023-01-01",
                realtime_end="2023-09-27",
                units="Billions of Chained 2012 Dollars",
            ),
            dict(
                common,
                realtime_start="2023-09-28",
                realtime_end="2023-12-31",
                units="Billions of Chained 2017 Dollars",
            ),
        ]
        self.assertIn("2012", metalook(rows, date(2023, 8, 31), "GDPC1")["units"])
        self.assertIn("2017", metalook(rows, date(2023, 9, 30), "GDPC1")["units"])

    def test_same_snapshot_prior_year_is_required(self):
        q = date(2024, 4, 1)
        self.assertIsNone(growth({q: Decimal(101)}, q))
        self.assertEqual(growth({date(2023, 4, 1): Decimal(100), q: Decimal(102)}, q), Decimal(2))

    def test_gdp_fiscal_year_and_unknown_release(self):
        row = {
            "base_year": "2022-23",
            "frequency": "Quarterly",
            "series": "Current",
            "quarter": "Q4",
            "indicator": "Gross Domestic Product",
            "constant_price": "154",
            "unit": "\u20b9 Crore",
        }
        receipt = {"retrieved_utc": "sample", "sha256_read": "test", "url": "test"}
        selected = record("gdp", row, receipt, "2024-25")
        self.assertEqual(selected["period_start"], "2025-01-01")
        self.assertIsNone(selected["documented_release"])
        with self.assertRaises(ValueError):
            record("gdp", dict(row, base_year="2011-12"), receipt, "2024-25")


@skipUnless(
    Path("data/coverage/us/evaluation.json").exists()
    and Path("data/coverage/india/selected.json").exists(),
    "requires local bounded evidence",
)
class VerifiedExtension(TestCase):
    def test_new_vintage_proves_same_day_denominator(self):
        p = read_us_panel("GDPC1", "2026-10-29")
        q = date(2026, 7, 1)
        self.assertEqual(p["values"][q], Decimal("24611.077"))
        self.assertIsNotNone(growth(p["values"], q))
        with self.assertRaises(ValueError):
            read_us_panel("GDPC1", "2026-10-23")

    def test_indian_endpoint_reconciles_official_statements(self):
        for k, length, key, value in (
            ("cpi", 167, date(2026, 11, 1), "110.43"),
            ("iip", 43, date(2026, 10, 1), "126.3"),
            ("gdp", 18, date(2026, 7, 1), "8138585"),
        ):
            p = history(k, read_india(k))
            self.assertEqual(len(p), length)
            self.assertEqual(p[key], Decimal(value))
