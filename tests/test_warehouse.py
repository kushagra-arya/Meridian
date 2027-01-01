"""Synthetic economic cases and offline publication checks. No network or new archive entries."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

import duckdb
import pyarrow.parquet as pq

from meridian.ingest.contracts import period
from meridian.warehouse import build as pipeline
from meridian.warehouse.catalog import EXAMPLES, VIEWS, connect, create_catalog
from meridian.warehouse.derive import comparable, monthly, pairs, ratio
from meridian.warehouse.normalize import classify, economic_error, exact
from meridian.warehouse.tables import SCHEMAS, write_tables

RULES = {"breaks": {}}


def definition(freq="M", base="2012"):
    return {
        "series_id": "test.IND.prices",
        "indicator": "prices",
        "frequency": freq,
        "country_iso3": "IND",
        "source": "test",
        "canonical_unit": "index",
        "definition_id": "basket" + base,
        "base_year": base,
        "comparability_key": "IND" + base,
        "seasonal_adjustment": "NSA",
        "measure_kind": "index",
        "currency": None,
        "scale": 0,
    }


def fixture(when, value, freq="M", base="2012", release="issue"):
    return {
        **definition(freq, base),
        "observation_id": str(when) + release,
        "period_start": when,
        "period_end": period(when, freq)[1],
        "source_release_id": release,
        "is_partial": False,
        "status": "published" if value is not None else "missing",
        "available_at": "2025-05-12",
        "availability_precision": "date",
        "value": None if value is None else Decimal(value),
    }


class EconomicRules(TestCase):
    def test_annual_change_needs_exact_calendar_lag(self):
        rows = [fixture(date(2023, 1, 1), "100"), fixture(date(2024, 1, 1), "105")]
        results = list(pairs(definition(), rows, RULES))
        self.assertEqual(len(results), 1)
        reg, change = results[0]
        self.assertEqual(
            (reg["canonical_unit"], change["value"], change["calculation"]), ("%", Decimal(5), "yoy")
        )
        self.assertEqual(change["parent_ids"], [r["observation_id"] for r in rows])
        rows[-1] = fixture(date(2024, 2, 1), "105")
        self.assertEqual(list(pairs(definition(), rows, RULES)), [])

    def test_quarterly_change_is_not_annualized(self):
        rows = [
            fixture(date(y, m, 1), v, "Q")
            for y, m, v in [(2023, 4, "80"), (2024, 1, "100"), (2024, 4, "104")]
        ]
        result = {d["calculation"]: d["value"] for _, d in pairs(definition("Q"), rows, RULES)}
        self.assertEqual(result, {"qoq": Decimal(4), "yoy": Decimal(30)})
        with self.assertRaises(ValueError):
            list(pairs(definition("A"), rows, RULES))

    def test_rate_difference_is_in_points(self):
        rows = [fixture(date(2024, 1, 1), "5"), fixture(date(2024, 2, 1), "5.25")]
        reg, row = next(pairs(definition(), rows, RULES, rate=True))
        self.assertEqual(reg["canonical_unit"], "percentage points")
        self.assertEqual(row["value"], Decimal("0.25"))

    def test_no_zero_missing_negative_or_projected_growth(self):
        for x, y in ((100, 0), (0, 100), (-1, 1), (1, None), (None, 1)):
            self.assertIsNone(ratio(x, y))
        a, b = fixture(date(2023, 1, 1), 100), fixture(date(2024, 1, 1), 105)
        for item in (dict(b, is_partial=True), dict(b, status="projected"), dict(b, status="estimate")):
            self.assertFalse(comparable(a, item, RULES))

    def test_cross_base_and_revision_boundary(self):
        a = fixture(date(2023, 1, 1), 100)
        b = fixture(date(2024, 1, 1), 105, base="2024")
        self.assertFalse(comparable(a, b, RULES))
        self.assertEqual(list(pairs(definition(), [a, b], RULES)), [])
        b = fixture(date(2024, 1, 1), 105, release="revised")
        self.assertFalse(comparable(a, b, RULES))
        self.assertFalse(
            comparable(
                a, dict(b, source_release_id="issue"), {"breaks": {"test.IND.prices": ["2023-05-01"]}}
            )
        )
        with self.assertRaises(ValueError):
            list(pairs(definition(), [a, a], RULES))

    def test_observed_day_mean_and_short_month(self):
        start = date(2024, 2, 1)
        rows = [
            fixture(start + timedelta(days=i), value, "D") for i, value in ((0, 10), (1, None), (4, 20))
        ]
        _, row = monthly(definition("D"), rows, date(2024, 2, 6))
        self.assertEqual(row["value"], Decimal(15))
        self.assertEqual((row["reported_days"], row["valid_days"], row["expected_days"]), (3, 2, 21))
        self.assertTrue(row["is_partial"])
        self.assertEqual(row["period_end"], date(2024, 2, 29))
        _, absent = monthly(definition("D"), [rows[1]], date(2024, 3, 1))
        self.assertIsNone(absent["value"])
        self.assertEqual(absent["status"], "missing")

    def test_known_scale_and_native_precision(self):
        self.assertEqual(exact("81,38,585"), Decimal(8138585))
        self.assertEqual(exact("5.00"), 5)
        self.assertEqual(exact("1.23456789012345678"), Decimal("1.23456789012345678"))
        with self.assertRaises(ValueError):
            exact("1.0000000000000000001")

    def test_outlook_and_unverified_estimates(self):
        reg = SimpleNamespace(source="imf")
        o = SimpleNamespace(
            period_label_native="2027",
            period_start=date(2027, 4, 1),
            period_end=date(2028, 3, 31),
            source_release_id="issue",
            source_published_at="2026-10-13",
            status="estimate",
            attributes={"latest_actual": "FY2025/26"},
        )
        self.assertEqual(classify(o, reg, date(2026, 12, 27)), "forward_estimate")
        o.status = "published"
        with self.assertRaises(ValueError):
            classify(o, reg, date(2026, 12, 27))

    def test_unknown_group_quarantine_reason(self):
        row = SimpleNamespace(
            period_start=date(2024, 1, 1),
            period_label_native="January 2024",
            attributes={"sector": "Rural"},
        )
        reg = SimpleNamespace(source="mospi", frequency="M", indicator="cpi_legacy_general")
        self.assertEqual(
            economic_error(row, reg, {"receipt_series": "All India/Combined"}, 100), "wrong_cpi_scope"
        )

    def test_sql_revision_and_frequency_isolation(self):
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE observations AS SELECT * FROM (VALUES
               ('a','A','2020-01-01','2020-12-31','2021-01-01',1,1,false,'published',10),
               ('a','A','2020-01-01','2020-12-31','2021-02-01',2,2,false,'published',11),
               ('q','Q','2020-01-01','2020-03-31','2021-01-01',1,3,false,'published',4),
               ('proj','A','2021-01-01','2021-12-31','2020-12-01',3,4,true,'projection',99)
               ) t(series_id,frequency,period_start,period_end,available_at,retrieved_at,observation_id,
                   is_external_projection,record_class,value)""")
            db.execute("CREATE VIEW latest_observations AS " + VIEWS["latest_observations"])
            self.assertEqual(
                db.execute("SELECT frequency,value FROM latest_observations ORDER BY 1").fetchall(),
                [("A", 11), ("Q", 4)],
            )


class CataloguePortability(TestCase):
    def test_moved_catalogue_keeps_its_snapshot_day_and_file_boundary(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / "original"
            original.mkdir()
            write_tables(original, {name: [] for name in SCHEMAS})
            cutoff = date(2024, 1, 1)
            catalogue = original / "meridian.duckdb"
            create_catalog(catalogue, original, cutoff)
            archive = catalogue.read_bytes()
            moved = original.rename(root / "moved")

            with connect(moved) as db:
                self.assertEqual(db.execute("SELECT snapshot_day()").fetchone(), (cutoff,))
                self.assertEqual(db.execute("SELECT count(*) FROM observed_inputs").fetchone(), (0,))
                with self.assertRaises(duckdb.Error):
                    db.execute("SELECT * FROM read_csv('config/series_catalog.yaml')")
            self.assertEqual((moved / catalogue.name).read_bytes(), archive)


@skipUnless(Path("data/backfill/2026-12-27/checkpoints").is_dir(), "requires local Phase 03 archive")
class SnapshotRegression(TestCase):
    def test_offline_rebuild_reopen_and_guardrails(self):
        with TemporaryDirectory(dir="data") as tmp:
            root = Path(tmp)
            with (
                patch.object(pipeline, "ROOT", root),
                patch.object(pipeline, "POINTER", root / "CURRENT.json"),
            ):
                folder, one, existing = pipeline.build()
                self.assertFalse(existing)
                folder2, two, existing = pipeline.build()
                self.assertTrue(existing)
                self.assertEqual((folder, one), (folder2, two))
                with connect(folder) as db:
                    for name in SCHEMAS:
                        n = pq.ParquetFile(folder / f"{name}.parquet").metadata.num_rows
                        self.assertEqual(db.execute(f"SELECT count(*) FROM {name}").fetchone()[0], n)
                    self.assertTrue(all(db.execute(sql).fetchall() for sql in EXAMPLES.values()))
                    self.assertEqual(
                        db.execute("""SELECT count(*) FROM observed_inputs
                       WHERE record_class!='published' OR is_external_projection""").fetchone()[0],
                        0,
                    )
                    with self.assertRaises(duckdb.Error):
                        db.execute("CREATE TABLE unwanted AS SELECT 1")
                    with self.assertRaises(duckdb.Error):
                        db.execute("SELECT * FROM read_csv('config/series_catalog.yaml')")
                self.assertEqual(pipeline.verify()[1], one)
                p = folder / "quarantine.parquet"
                p.write_bytes(b"broken")
                with self.assertRaises(ValueError):
                    pipeline.verify()
