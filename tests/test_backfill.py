"""Synthetic backfill tests. All network calls are stubbed. No production archives modified."""

from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from test_ingestion import cell, definition, reply, wdi_page

from meridian.backfill.archive import Campaign, HistoricalClient, Limit
from meridian.backfill.cli import collect, effective_jobs
from meridian.backfill.plan import inventory, load, select
from meridian.backfill.report import summary
from meridian.ingest.runner import execute
from meridian.ingest.storage import inspect_run
from meridian.ingest.transport import ProviderError


class BackfillTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat, cls.cfg = load()
        cls.jobs = effective_jobs(inventory(cls.cat, cls.cfg), cls.cfg)
        cls.pilot = next(j for j in cls.jobs if j.pilot and j.query.source == "wdi")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = Campaign(self.root, self.cfg)

    def synthetic(self, job=None, save=True):
        job = job or self.pilot
        client = HistoricalClient(job, self.cat, self.state, ["IND"])
        client.sleep = lambda _: None
        with patch("meridian.http.get", side_effect=[definition(), wdi_page(cell(), size=500)]):
            result = execute(self.cat, job.query, archive=self.state, client=client)
        self.assertEqual(result.manifest.state, "success")
        if save:
            self.state.checkpoint(job, result, client.counts)
        return result

    def test_resume_after_clean_restart_and_duplicate_fetch(self):
        first = self.synthetic()
        fresh = Campaign(self.root, self.cfg)
        self.assertTrue(fresh.verify(self.pilot))
        with patch("meridian.http.get") as request, redirect_stdout(StringIO()):
            self.assertEqual(collect(self.cat, fresh, [self.pilot], [self.pilot]), 0)
            request.assert_not_called()
        self.assertEqual(fresh.calls.total(), 2)
        self.assertEqual(list(fresh.root.glob("*/*/*/manifest.json")), [first.path / "manifest.json"])

    def test_interrupted_after_rename(self):
        result = self.synthetic(save=False)
        fresh = Campaign(self.root, self.cfg)
        self.assertFalse(fresh.verify(self.pilot))
        fresh.recover([self.pilot])
        self.assertTrue(fresh.verify(self.pilot))
        self.assertEqual(inspect_run(result.path)[0].records, 1)
        self.assertEqual(fresh.calls.total(), 2)

    def test_narrower_range_uses_completed_bundle(self):
        self.synthetic()
        filtered = select(
            self.cat,
            [self.pilot],
            SimpleNamespace(
                source="wdi",
                country="IND",
                series=None,
                start=date(2024, 1, 1),
                end=date(2024, 12, 31),
                pilot=False,
            ),
        )
        with patch("meridian.http.get") as get, redirect_stdout(StringIO()):
            self.assertEqual(collect(self.cat, self.state, filtered, [self.pilot]), 0)
            get.assert_not_called()

    def test_plan_and_dry_run_are_offline(self):
        from meridian.__main__ import main

        with (
            patch("sys.argv", ["meridian", "backfill", "--dry-run", "--source", "fred"]),
            patch("meridian.http.get") as request,
            patch("meridian.backfill.cli.writer") as writer,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(main(), 0)
            writer.assert_not_called()
            request.assert_not_called()

    def test_interrupted_before_checkpoint(self):
        self.synthetic()
        checkpoint = self.root / "checkpoints" / (self.pilot.key + ".json")
        checkpoint.unlink()
        fresh = Campaign(self.root, self.cfg)
        fresh.recover([self.pilot])
        self.assertTrue(fresh.verify(self.pilot))
        self.assertTrue(checkpoint.is_file())

    def test_tampered_manifest_and_payload_fail_closed(self):
        result = self.synthetic()
        path = result.path / "manifest.json"
        raw = path.read_bytes()
        path.write_bytes(raw + b" ")
        with self.assertRaises(ValueError):
            self.state.verify(self.pilot)
        path.write_bytes(raw)
        next((result.path / "raw").glob("*.bin")).write_bytes(b"broken")
        with self.assertRaises(ValueError):
            self.state.verify(self.pilot)

    def test_rate_limit_reservation_and_resume_budget(self):
        client = HistoricalClient(self.pilot, self.cat, self.state, ["IND"])
        client.sleep = lambda _: None
        with patch("meridian.http.get", return_value=reply(None, 429, after="120")) as get:
            with self.assertRaises(ProviderError):
                client.get("https://api.worldbank.org/v2/test")
            self.assertEqual(get.call_count, 1)
        cfg = self.cfg.model_copy(update={"max_requests": 1})
        fresh = Campaign(self.root, cfg)
        with self.assertRaises(Limit):
            fresh.reserve("wdi", "api.worldbank.org", 1024, self.pilot, "data")

    def test_interrupted_request_charged_and_storage_limit(self):
        self.state.reserve("wdi", "api.worldbank.org", 100, self.pilot, "data")
        fresh = Campaign(self.root, self.cfg)
        self.assertEqual(fresh.bytes, 101)
        with self.assertRaises(Limit):
            fresh.room(self.cfg.max_archive_bytes)
        with self.assertRaises(Limit):
            fresh.reserve("wdi", "api.worldbank.org", self.cfg.max_download_bytes, self.pilot, "data")

    def test_invalid_local_input_never_publishes_rows(self):
        job = next(j for j in self.jobs if j.query.source == "rbi")
        bad = self.root / "invalid.xlsx"
        bad.write_text("<html>no workbook</html>")
        result = execute(self.cat, job.query, archive=self.state, local_file=bad)
        self.assertEqual(result.manifest.state, "failed")
        self.assertEqual(result.manifest.records, 0)

    def test_reconcile_receipts_and_coverage(self):
        result = self.synthetic()
        data, _, _ = summary(self.cat, self.state, [self.pilot])
        self.assertEqual(data["overall"]["jobs_completed"], 1)
        self.assertEqual(data["overall"]["rows"], 1)
        self.assertEqual(data["overall"]["requests"], 2)
        self.assertEqual(
            data["overall"]["raw_bytes"], sum(t.size_bytes for t in result.manifest.retrievals)
        )

    def test_filter_only_narrows_approved_jobs(self):
        opts = SimpleNamespace(
            source="fred",
            country="USA",
            series="GDPC1",
            start=date(2019, 1, 1),
            end=date(2021, 12, 31),
            pilot=False,
        )
        items = select(self.cat, self.jobs, opts)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].query.start, opts.start)
        self.assertEqual(items[0].query.end, opts.end)
        opts.country = "WLD"
        with self.assertRaises(ValueError):
            select(self.cat, self.jobs, opts)

    def test_unique_canonical_jobs_and_vintage_bounds(self):
        self.assertEqual(len(self.jobs), len({j.key for j in self.jobs}))
        self.assertEqual(sum(j.pilot for j in self.jobs), 3)
        for job in self.jobs:
            q = job.query
            if q.source == "alfred":
                self.assertLessEqual(q.end, q.as_of)
                self.assertLess(q.as_of, self.cfg.archive)
