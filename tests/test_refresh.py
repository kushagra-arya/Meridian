"""Offline operational tests. All updates and outages here are synthetic fixtures."""

import io
import json
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from zipfile import ZipFile

from test_ingestion import make_query, reply

from meridian.backfill.archive import save, writer
from meridian.ingest.contracts import digest
from meridian.ingest.registry import Catalogue
from meridian.ingest.runner import execute
from meridian.ingest.storage import Archive
from meridian.ingest.transport import Client, ProviderError
from meridian.operations import merge, plan, service, transfer
from meridian.operations.pipeline import Session, inspect_result, update_source
from meridian.warehouse import build as warehouse
from meridian.warehouse.catalog import connect

DAY = date(2026, 12, 27)


def selection(**kwargs):
    return SimpleNamespace(
        **(
            {
                "source": None,
                "country": None,
                "series": None,
                "start": None,
                "end": None,
                "file": None,
                "retry_failed": False,
                "dry_run": False,
                "verbose": False,
            }
            | kwargs
        )
    )


class OperationsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalogue()
        cls.cfg = plan.settings()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def source(self, source, query, responses):
        with (
            patch("meridian.http.get", side_effect=responses) as http,
            patch("meridian.operations.pipeline.time.monotonic", side_effect=range(0, 1000, 10)),
        ):
            data = update_source(
                source,
                [query],
                self.cat,
                self.cfg["providers"][source],
                {},
                DAY,
                self.root,
                Session(self.cfg),
                Mock(),
            )
        return data, http.call_count

    def test_missing_credentials_never_logged_or_requested(self):
        with patch("meridian.http.fred_key", return_value=""):
            (result, refs), calls = self.source("fred", make_query("fred", "GDPC1", "USA"), [])
        self.assertEqual((calls, result["error"], refs), (0, "credential_required", []))
        self.assertEqual(service.decide([result], self.cfg), 2)

    def test_bad_schema_core_fails_closed(self):
        (result, refs), calls = self.source(
            "wdi", make_query(), [reply({"secret": "sensitive-test-only"})]
        )
        self.assertEqual((calls, result["status"], refs), (1, "failed", []))
        self.assertEqual(service.decide([result], self.cfg), 2)
        for f in self.root.rglob("*"):
            if f.is_file():
                self.assertNotIn(b"sensitive-test-only", f.read_bytes())

    def test_optional_failure_partial_and_retry(self):
        (result, _refs), _ = self.source(
            "oecd", make_query("oecd", "leading_indicator", "USA"), [reply(None, 429)]
        )
        self.assertEqual(result["http"], 429)
        ok = {"source": "wdi", "status": "changed", "runs": [{"series_id": "wdi.IND.real_gdp_growth"}]}
        self.assertEqual(service.decide([result, ok], self.cfg), 1)
        health = service.mark({}, [result, ok], self.cfg, DAY)
        self.assertEqual(health["wdi"]["last_complete"], str(DAY))
        self.assertEqual(health["oecd"]["failed"], ["oecd.USA.leading_indicator"])
        tasks = plan.plan(
            self.cat,
            self.cfg,
            DAY,
            [
                {"series_id": id, "source": id.split(".")[0]}
                for id in ("wdi.IND.real_gdp_growth", "oecd.USA.leading_indicator")
            ],
            health,
            selection(retry_failed=True),
        )
        self.assertEqual([src for src, _, _ in tasks], ["oecd"])

    def test_changed_metadata_rejected_and_numeric_repeats(self):
        data = Mock(
            slot=("s",), status="published", value_native="5.00", status_native=None, metadata_version="a"
        )
        prior = {data.slot: (Decimal(5), "published", None, "a")}
        self.assertEqual(merge.changes([data], prior), [])
        data.metadata_version = "b"
        with self.assertRaises(ValueError):
            merge.changes([data], prior)
        data.metadata_version = "a"
        data.status = "missing"
        with self.assertRaises(ValueError):
            merge.changes([data], prior)

    def test_new_edition_does_not_replace_old_one(self):
        original = Mock(
            slot=("imf", "period", "release-1"),
            value_native="5",
            status="projected",
            status_native=None,
            metadata_version="x",
        )
        revision = Mock(
            slot=("imf", "period", "release-2"),
            value_native="5",
            status="projected",
            status_native=None,
            metadata_version="x",
        )
        self.assertEqual(
            merge.changes([revision], {original.slot: merge.observed_signature(original)}), [revision]
        )

    def test_held_on_critical_failure(self):
        updated = {
            "source": "oecd",
            "status": "changed",
            "runs": [{"series_id": "oecd.USA.leading_indicator"}],
        }
        state = service.mark({}, [updated], self.cfg, DAY, critical=True)
        self.assertEqual(updated["status"], "held")
        self.assertNotIn("last_complete", state["oecd"])

    def test_archived_countries_are_never_refreshed(self):
        latest = [
            {"series_id": f"wdi.{code}.real_gdp_growth", "source": "wdi"}
            for code in ("IND", "USA", "DEU")
        ]
        tasks = plan.plan(self.cat, self.cfg, DAY, latest, {}, selection(source="wdi"))
        self.assertEqual({q.country for _, _, queries in tasks for q in queries}, {"USA", "IND"})
        with self.assertRaises(ValueError):
            plan.plan(self.cat, self.cfg, DAY, latest, {}, selection(source="wdi", country="DEU"))

    def test_daily_cadence_and_explicit_range(self):
        latest = [
            {"series_id": "fred.USA.real_gdp", "source": "fred"},
            {"series_id": "wdi.IND.real_gdp_growth", "source": "wdi"},
        ]
        state = {k: {"last_complete": "2026-12-25"} for k in ["wdi", "fred"]}
        tasks = plan.plan(self.cat, self.cfg, DAY, latest, state, selection())
        self.assertEqual([(s, a) for s, a, q in tasks if q], [("fred", "due"), ("wdi", "not_due")])
        self.assertEqual(tasks[0][2][0].start, date(2024, 10, 1))
        with self.assertRaises(ValueError):
            plan.plan(
                self.cat,
                self.cfg,
                DAY,
                latest,
                state,
                selection(source="fred", series="GDPC1", start=date(2000, 1, 1)),
            )

    def test_writer_contention_and_interrupted_run(self):
        with writer(self.root), self.assertRaises(OSError), writer(self.root):
            self.fail("concurrent writer")
        save(self.root / "runs" / "synthetic" / "start.json", {"synthetic": True})
        self.assertEqual(service.reconcile(self.root), ["synthetic"])
        self.assertFalse(service.reconcile(self.root))

    def test_unsafe_import_or_wrong_hash(self):
        package = self.root / "synthetic.zip"
        with ZipFile(package, "w") as z:
            z.writestr(
                "inventory.json",
                json.dumps({"version": 1, "members": {"warehouse/../out.json": digest(b"x")}}),
            )
            z.writestr("warehouse/../out.json", b"x")
        for h in ("0" * 64, digest(package.read_bytes())):
            with self.assertRaises(ValueError):
                transfer.unpack(package, h, self.root)
        self.assertFalse((self.root / "out.json").exists())

    def test_refresh_dry_run_never_writes_or_authenticates(self):
        with (
            patch.object(service, "STATE", self.root / "missing"),
            patch.object(warehouse, "POINTER", self.root / "missing"),
            patch.object(warehouse, "build") as build,
            patch.object(service, "update_source") as update,
            patch.object(service, "save") as write,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(service.perform(selection(dry_run=True)), 0)
            build.assert_not_called()
            update.assert_not_called()
            write.assert_not_called()

    def test_stale_flag_separate_from_provider_failure(self):
        rows = [
            {
                "source": "fred",
                "series_id": "fred.USA.real_gdp",
                "country_iso3": "USA",
                "latest_realized": date(2025, 12, 31),
                "frequency": "Q",
                "stale_after_days": 120,
            }
        ]
        rows.append({**rows[0], "source": "wdi", "country_iso3": "DEU", "series_id": "wdi.DEU.population"})
        with patch.object(service, "connect"), patch.object(service, "records", return_value=rows):
            result = service.monitor(self.root, DAY, {"fred": {"failed": ["fred.USA.real_gdp"]}})
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["failed"])
        self.assertEqual(result[0]["stale_status"], "stale")

    def test_controller_partial_commit_excludes_failed_optional(self):
        good = {"source": "fred", "status": "changed", "requests": 1, "runs": [{"series_id": "a"}]}
        failed = {
            "source": "oecd",
            "status": "failed",
            "requests": 1,
            "runs": [],
            "failed": ["b"],
            "error": "http_error",
        }
        stage = self.root / "state.json"
        directory = self.root / "warehouse"
        directory.mkdir()
        meta = {"snapshot_id": "previous", "as_of": "2026-01-01"}
        updated = {**meta, "snapshot_id": "new"}
        steps = [("fred", "due", []), ("oecd", "due", [])]
        with (
            patch.object(service, "STATE", stage),
            patch.object(service, "HOME", self.root),
            patch.object(warehouse, "POINTER", directory),
            patch.object(warehouse, "verify", return_value=(directory, meta)),
            patch.object(service, "can_publish"),
            patch.object(service, "inventory", return_value=([], {})),
            patch.object(service, "plan", return_value=steps),
            patch.object(service, "sync"),
            patch.object(service, "open_history"),
            patch.object(service, "monitor", return_value=[]),
            patch("meridian.operations.gate.module_assessment", return_value=([], [], [])),
            patch.object(service, "update_source", side_effect=[(good, ["valid"]), (failed, [])]),
            patch.object(warehouse, "build", return_value=(directory, updated, False)) as build,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(service.perform(selection()), 1)
        self.assertEqual(build.call_args.kwargs["entries"], ["valid"])
        self.assertEqual(json.loads(stage.read_bytes())["sources"]["oecd"]["failed"], ["b"])

    def test_automatic_date_controls_and_budget(self):
        session = Session({**self.cfg, "max_requests": 1})
        session.reserve(128)
        with self.assertRaises(ProviderError):
            session.reserve(128)
        with self.assertRaises(ValueError):
            plan.window(
                self.cat.entries["fred.USA.treasury_10y"],
                "fred",
                self.cfg["providers"]["fred"],
                DAY,
                {},
                selection(start=date(2024, 1, 1)),
            )


@skipUnless(
    Path("data/warehouse/CURRENT.json").is_file(), "needs private archive for isolated integration"
)
class SyntheticPublication(TestCase):
    def test_new_and_corrected_data_then_interrupted_publish(self):
        # Local temporary destination only. Real source calls are forbidden in this fixture.
        with TemporaryDirectory(dir="data") as tmp:
            temp = Path(tmp).resolve().relative_to(Path.cwd().resolve())
            store = temp / "warehouse"
            ops = temp / "operations"
            with (
                patch.object(warehouse, "ROOT", store),
                patch.object(warehouse, "POINTER", store / "CURRENT.json"),
                patch.object(merge, "HOME", ops),
            ):
                first, meta, _ = warehouse.build()
                original = warehouse.POINTER.read_bytes()
                cat = Catalogue()
                _, prior = plan.inventory(first)
                q = make_query("fred", "GDPC1", "USA", "1999-10-01", "2000-01-01")
                info = cat.evidence["fred_meta:GDPC1"]["metadata"]
                stamp = {"realtime_start": "2026-12-26", "realtime_end": "2026-12-26"}
                obs = [
                    dict(stamp, date="1999-10-01", value="1000.001"),
                    dict(stamp, date="2000-01-01", value="1001.002"),
                ]
                c = Client(
                    "fred",
                    cat.settings.providers["fred"],
                    sleep=Mock(),
                    request=Mock(
                        side_effect=[
                            reply({"seriess": [dict(info, id="GDPC1")]}),
                            reply({"offset": 0, "count": 2, "observations": obs}),
                        ]
                    ),
                )
                c.authenticate = Mock()
                result = execute(cat, q, archive=Archive(ops / "runs" / "case"), client=c)
                delta, new, revised = inspect_result(result, cat, prior, DAY)
                self.assertEqual((new, revised), (1, 1))
                entries = [merge.descriptor(result, delta)]
                with self.assertRaises(InterruptedError):
                    warehouse.build(
                        entries=entries, day=DAY, before_commit=Mock(side_effect=InterruptedError())
                    )
                self.assertEqual(warehouse.POINTER.read_bytes(), original)
                self.assertEqual(warehouse.verify()[1], meta)
                next_folder, next_meta, _ = warehouse.build(
                    entries=entries, day=DAY, before_commit=service.can_publish
                )
                self.assertNotEqual(next_folder, first)
                self.assertEqual(warehouse.verify()[1], next_meta)
                with connect(next_folder) as db:
                    self.assertEqual(
                        db.execute("select count(*) from observations").fetchone()[0],
                        meta["tables"]["observations"]["rows"] + 1,
                    )
                    self.assertEqual(
                        db.execute(
                            "select value from observations where series_id='fred.USA.real_gdp' and period_start='2000-01-01'"
                        ).fetchone()[0],
                        Decimal("1001.002"),
                    )
                _, latest = plan.inventory(next_folder)
                self.assertFalse(merge.changes(result.observations, latest))
                rebuilt, _, prior_exists = warehouse.build()
                self.assertTrue(prior_exists)
                self.assertEqual(rebuilt, next_folder)
