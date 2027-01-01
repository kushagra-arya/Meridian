"""Synthetic date/edition/late-arrival fixtures plus separately identified real archive assertions."""

import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from meridian.pit import History, open_history
from meridian.pit.access import Point, bounds
from meridian.pit.journal import sync
from meridian.pit.readiness import (
    audit_methods,
    coverage,
    eligibility,
    exact_yoy,
)

RULES = {"initial": {}, "pseudo": {"fred": {"M": 1, "Q": 1}}}


def sample(id="first", time="2025-02-12T12:00:00Z", value="100.00", **extra):
    fields = {
        "series_id": "fred.USA.test",
        "period_start": date(2025, 1, 1),
        "period_end": date(2025, 1, 31),
        "period_label_native": "2025-01-01",
        "frequency": "M",
        "value": Decimal(value),
        "canonical_unit": "index",
        "status": "published",
        "record_class": "published",
        "definition_id": "one",
        "available_at": time,
        "availability_precision": "timestamp",
        "availability_basis": "local_first_seen",
        "source_release_id": None,
        "source_published_at": None,
        "first_seen_at": time,
        "retrieved_at": time,
        "observation_id": id,
        "raw_payload_id": "payload-" + id,
        "run_id": "run-" + id,
    }
    return Point(**{**fields, **extra})


def asof(when, value="1"):
    attrs = {"realtime_start": when, "realtime_end": when, "latest_vintage_on_or_before_cutoff": when}
    return sample(
        when,
        value=value,
        series_id="alfred.USA.test",
        source_release_id=when,
        available_at=when,
        availability_precision="date",
        availability_basis="verified_historical_vintage",
        attributes_json=json.dumps(attrs),
    )


class TemporalTests(TestCase):
    def test_timestamp_and_offset(self):
        h = History([sample()], RULES)
        self.assertFalse(h.as_of("2025-02-12T17:29:59+05:30"))
        self.assertEqual(len(h.as_of("2025-02-12T17:30:00+05:30")), 1)
        self.assertEqual(len(h.as_of("2025-02-12")), 1)
        with self.assertRaises(ValueError):
            bounds(datetime(2025, 2, 12, 15))  # noqa: DTZ001 - deliberate invalid input

    def test_date_only_no_fabricated_intraday_time(self):
        h = History([asof("2025-02-12")], RULES)
        self.assertFalse(h.as_of("2025-02-12T23:59:59Z"))
        self.assertTrue(h.as_of("2025-02-12"))
        self.assertTrue(h.as_of("2025-02-13T04:00:00+02:00"))
        self.assertFalse(h.initial_release())

    def test_late_arrival_and_unverified(self):
        late = sample(time="2025-11-01T13:00:00Z")
        h = History([late], RULES)
        self.assertFalse(h.as_of("2025-09-30"))
        self.assertTrue(h.as_of("2025-11-01"))
        unknown = replace(
            late, availability_basis="unknown", available_at=None, availability_precision="unknown"
        )
        self.assertFalse(History([unknown], RULES).as_of("2026-12-31"))
        broken = replace(asof("2025-06-01"), attributes_json="{}")
        self.assertFalse(History([broken], RULES).as_of("2026-12-31"))

    def test_local_revision_duplicate_and_journal_idempotence(self):
        old = sample()
        same = sample("duplicate", "2025-03-02T05:00:00Z")
        changed = sample("revision", "2025-04-17T10:00:00Z", "101.25")
        h = History([changed, same, old, changed], RULES)
        self.assertEqual(h.as_of("2025-04-16"), [old])
        self.assertEqual(h.latest(), [changed])
        self.assertEqual(h.revisions(cutoff="2025-04-16"), [])
        (e,) = h.revisions()
        self.assertEqual(e["before"]["raw_payload_id"], old.raw_payload_id)
        self.assertEqual(e["after"]["run_id"], changed.run_id)
        self.assertIsNone(e["published_at"])
        self.assertEqual(e["change_observed_at"], changed.retrieved_at)
        with TemporaryDirectory() as d:
            self.assertEqual(sync(h, Path(d)), 1)
            self.assertEqual(sync(h, Path(d)), 0)
            new = sample("third", "2025-06-01T12:00:00Z", "99")
            self.assertEqual(sync(History([old, changed, new], RULES), Path(d)), 1)
            self.assertEqual(len(list((Path(d) / "changes").glob("*.json"))), 2)

    def test_alfred_revision_and_withdrawn_value(self):
        a = asof("2025-04-15")
        b = asof("2025-05-15", "2")
        missing = replace(asof("2025-06-15"), status="missing", record_class="missing", value=None)
        h = History([b, missing, a], RULES)
        self.assertEqual(h.as_of("2025-04-30"), [a])
        self.assertEqual(h.as_of("2025-05-31"), [b])
        self.assertFalse(h.as_of("2025-06-30"))
        self.assertEqual(h.as_of("2025-06-30", missing=True), [missing])
        self.assertEqual(len(h.coverage_by_vintage()), 3)

    def test_editions_and_observed_exclusion(self):
        def edition(release, value):
            return sample(
                release,
                value=value,
                series_id="imf.IND.test",
                source_release_id="WEO " + release,
                status="estimate",
                record_class="forward_estimate",
                period_start=date(2027, 4, 1),
                period_end=date(2028, 3, 31),
                frequency="A",
                available_at=release,
                source_published_at=release,
                availability_precision="timestamp",
                availability_basis="documented_release",
            )

        old = edition("2026-04-13T02:00:00Z", "2")
        later = edition("2026-10-13T02:00:00Z", "3")
        h = History([old, later], RULES)
        self.assertFalse(h.as_of("2030-01-01"))
        self.assertFalse(h.latest())
        self.assertFalse(h.as_of("2026-04-12", lane="projections"))
        self.assertEqual(h.as_of("2026-10-13T01:59:59Z", lane="projections"), [old])
        self.assertEqual(h.as_of("2026-10-13T02:00:00Z", lane="projections"), [later])
        self.assertEqual(h.revisions()[0]["kind"], "edition_update")

    def test_pseudo_remains_separate(self):
        p = sample(time="2026-01-01T04:00:00Z")
        h = History([p], RULES)
        self.assertEqual(h.pseudo_real_time("2025-02-28", p.series_id)["points"], [p])
        self.assertFalse(h.pseudo_real_time("2025-02-27", p.series_id)["points"])
        self.assertFalse(h.as_of("2025-02-28"))
        self.assertFalse(h.initial_release())

    def test_transforms_and_calendar_denominators(self):
        a = sample()
        b = replace(a, period_start=date(2026, 1, 1), value=Decimal(105))
        self.assertEqual(exact_yoy([a, b]), {b.period_start: Decimal(5)})
        self.assertFalse(exact_yoy([a, replace(b, definition_id="other")]))
        self.assertFalse(exact_yoy([a, replace(b, source_release_id="other")]))
        self.assertFalse(exact_yoy([a, replace(b, record_class="projection")]))
        dates = {date(2024, m, 1) for m in [1, 4, 10]}
        stats = coverage(dates, dates, 3)
        self.assertEqual((stats["longest_segment"], stats["missing_slots"]), (2, 1))

    def test_quarter_count_not_signal_count(self):
        quarters = {date(2025, m, 1) for m in (1, 4, 7, 10)}
        signals = {date(2025, m, 1) for m in range(1, 13)}
        policy = {"train": 1, "recent": 1}
        for m in (1, 2, 3):
            origins = eligibility(quarters, signals, "gdp_nowcast", m, policy)
            self.assertEqual(len(origins), 3)
            self.assertEqual(origins[0][0].month, 3 + m)


@skipUnless(Path("data/warehouse/CURRENT.json").exists(), "real warehouse required")
class RealVintageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = open_history()

    def test_real_gdp_revision(self):
        sid = "alfred.USA.real_gdp"

        def q3(d):
            return [p.value for p in self.h.as_of(d, sid) if p.period_start == date(2026, 7, 1)]

        self.assertEqual(q3("2026-10-28"), [])
        self.assertEqual(q3("2026-10-29"), [Decimal("24611.077")])
        self.assertEqual(q3("2026-11-30"), [Decimal("24665.201")])
        self.assertEqual(q3("2026-12-26"), [Decimal("24663.36")])
        self.assertEqual(len(self.h.initial_release(sid)), 3)
        self.assertEqual(len(self.h.initial_release()), 4)
        self.assertEqual(len(self.h.revisions()), 87)

    def test_no_projection_or_early_local_history(self):
        self.assertEqual(self.h.as_of("2026-10-13T01:59:59Z", lane="projections"), [])
        self.assertEqual(len(self.h.as_of("2026-10-13T02:00:00Z", lane="projections")), 210)
        rows = self.h.as_of("2026-12-26")
        self.assertFalse(any(x.source in ("wdi", "fred", "oecd", "mospi") for x in rows))
        self.assertTrue(all(x.lane == "observed" and x.period_end <= date(2026, 12, 26) for x in rows))

    def test_effective_origins(self):
        rows, origins, proof = audit_methods(self.h, ["USA", "IND"])
        self.assertEqual(len(proof), 6)
        self.assertFalse(any(x["verified_origins"] for x in rows))
        self.assertTrue(all(x["status"] == "BLOCKED" for x in rows if x["country"] == "IND"))
        self.assertTrue(all(x["country"] == "USA" for x in origins))
        self.assertTrue(all(r["usable_periods"] <= 103 for r in rows if r["method"] == "gdp_nowcast"))
