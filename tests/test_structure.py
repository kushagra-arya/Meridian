"""Labelled synthetic algorithm fixtures and independent local snapshot checks."""

from datetime import date, timedelta
from pathlib import Path
from unittest import TestCase, skipUnless

import numpy as np
import yaml

from meridian.ingest.contracts import shift_month
from meridian.models import breaks, regimes
from meridian.models.evidence import Evidence, Point
from meridian.models.regimes.mixture import screen

CFG = yaml.safe_load(Path("config/structure.yaml").read_bytes())


def synthetic(values, step=1, offset=0):
    rows = []
    for i, y in enumerate(values):
        t = shift_month(date(2010, 1, 1), offset + i * step)
        rows.append(
            Point(
                period=t,
                end=shift_month(t, step) - timedelta(days=1),
                value=y,
                observation_id=f"fixture-{t}",
                available_at="2026-04-01T00:00:00Z",
            )
        )
    return rows


class SyntheticRegimes(TestCase):
    def test_quadrant_and_boundary(self):
        for g, a in [(1, "expansion"), (-1, "slowdown")]:
            for c, b in [(1, "inflationary"), (-1, "disinflationary")]:
                self.assertEqual(regimes.quadrant(g, c, 0.1), b + "_" + a)
        for edge in (-0.1, 0, 0.1):
            self.assertEqual(regimes.quadrant(edge, 1, 0.1), "near_threshold")
        self.assertIsNone(regimes.quadrant(1, None, 0.1))

    def test_centroid_ambiguity(self):
        labels = regimes.centroid_labels([(1, 2), (1, 3), (0.05, -1), (-1, -1)], 0.1)
        self.assertEqual(labels, [None, None, None, "disinflationary_slowdown"])

    def test_exact_end_month_and_missing(self):
        g = synthetic(range(6), 3)
        c = synthetic(range(18))
        rows = regimes.align(g, c, 2, 0.1)
        self.assertEqual(rows[2].cpi, 8)
        self.assertEqual(rows[2].growth_change, 1)
        self.assertEqual(rows[2].inflation_change, 3)
        self.assertEqual(rows[2].pseudo_day, date(2010, 10, 31))
        self.assertIsNone(rows[0].rule)
        c.pop(8)
        gaps = regimes.align(g, c, 2, 0.1)
        self.assertTrue(all(r.missing for r in gaps[2:5]))
        self.assertFalse(gaps[-1].missing)
        _, intervals, trans = regimes.path_summary([rows[2], gaps[3], rows[4]], "rule")
        self.assertEqual(len(intervals), 2)
        self.assertFalse(trans)

    def test_scaling_is_frozen_and_probabilities_normalized(self):
        rng = np.random.default_rng(77)
        x = np.vstack([rng.normal(loc=m, scale=0.2, size=(40, 2)) for m in (-2, 2)])
        with regimes.single_thread():
            model, _ = screen(x, CFG["regimes"])
            self.assertIsNotNone(model)
            expected = np.clip(x, *np.quantile(x, [0.05, 0.95], axis=0)).mean(axis=0)
            np.testing.assert_allclose(model.scaler.mean_, expected)
            old = model.probabilities(x)
            extended = model.probabilities(np.vstack([x, [1e6, -1e6]]))
            np.testing.assert_allclose(extended[:-1], old)
            np.testing.assert_allclose(extended.sum(axis=1), 1)
            np.testing.assert_allclose(model.scaler.mean_, expected)


class SyntheticBreaks(TestCase):
    def test_no_break(self):
        self.assertEqual(breaks.cuts(np.ones(100), 12, 5), [])
        self.assertEqual(breaks.cuts([0, 1] * 60, 12, 20), [])
        self.assertRaises(ValueError, breaks.cuts, [1, np.nan, 2], 3, 1)

    def test_change_point_and_minimum(self):
        self.assertEqual(breaks.cuts([0] * 30 + [4] * 30, 12, 6), [30])
        self.assertFalse(breaks.cuts([0] * 11 + [4] * 12, 12, 1))
        rows = synthetic([0] * 60 + [4] * 60)
        result = breaks.segment(rows, 24, 108, CFG["breaks"], "M")
        shift = next(b for b in result.candidates if b.primary and b.channel == "mean")
        self.assertEqual(shift.period, rows[60].period)
        self.assertEqual(shift.statistic_change, 4)
        self.assertEqual(shift.sensitivity, "stable")
        self.assertEqual(shift.before.last, rows[59].period)
        self.assertEqual(shift.after.first, rows[60].period)
        self.assertTrue(all(min(b.before.n, b.after.n) >= 24 for b in result.candidates))
        self.assertEqual(result.rolling[0].window_end, rows[47].period)

    def test_variability_channel(self):
        rows = synthetic([-0.1, 0.1] * 40 + [-4.0, 4.0] * 40)
        result = breaks.segment(rows, 24, 108, CFG["breaks"], "M")
        self.assertTrue(
            any(
                b.primary and b.channel == "variability" and b.statistic_change > 0
                for b in result.candidates
            )
        )
        self.assertFalse(any(b.primary and b.channel == "mean" for b in result.candidates))

    def test_methodology_and_holes(self):
        rows = synthetic(range(60))
        spans, mixed = breaks.partition(rows[:9] + rows[10:], 1, date(2012, 1, 1))
        self.assertEqual(list(map(len, spans)), [9, 14, 24])
        self.assertEqual(len(mixed), 12)
        self.assertEqual(spans[-1][0].period, date(2013, 1, 1))
        self.assertFalse(breaks.segment(spans[-1], 24, 108, CFG["breaks"], "M").used)


@skipUnless(
    Path("data/warehouse/CURRENT.json").exists() and Path("data/coverage/india/selected.json").exists(),
    "requires private approved warehouse",
)
class RealStructure(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Evidence()
        cls.r = regimes.analyze(cls.e)

    def test_no_lookahead(self):
        self.assertRaisesRegex(ValueError, "No complete YoY", Evidence("2026-12-26").load, "usa_gdp")
        self.assertRaises(ValueError, regimes.analyze, self.e, "IND")
        self.assertRaises(ValueError, breaks.analyze, "ind_gdp", self.e)
        self.assertEqual(self.r.current.start, date(2026, 7, 1))
        self.assertEqual(self.r.current.rule, "inflationary_slowdown")
        self.assertTrue(
            all(
                r.known_from is None or date.fromisoformat(r.known_from[:10]) <= self.e.cutoff
                for r in self.r.history
            )
        )
        self.assertEqual(sum(r.phase == "forward_pseudo" for r in self.r.history), 21)
        self.assertEqual(sum(r.phase == "training" for r in self.r.history), 80)
        self.assertFalse(self.r.centers)
        self.assertIsNone(self.r.current.probabilities)

    def test_transition_probabilities_and_coverage(self):
        self.assertEqual(sum(r.count for r in self.r.transitions), 100)
        self.assertEqual(sum(i.periods for i in self.r.intervals), 101)
        for label in self.r.counts["rule"]:
            self.assertAlmostEqual(
                sum(t.probability for t in self.r.transitions if t.previous == label), 1
            )
        self.assertEqual(regimes.Result.model_validate_json(self.r.model_dump_json()), self.r)

    def test_india_and_us_exclusions(self):
        ind = breaks.analyze("ind_cpi", self.e)
        self.assertEqual(len(ind.excluded_mixed), 12)
        self.assertEqual(ind.methodology.period, date(2025, 1, 1))
        self.assertEqual([(s.span.n, s.used) for s in ind.segments], [(132, True), (11, False)])
        us = breaks.analyze("usa_cpi", self.e)
        self.assertEqual([s.span.n for s in us.segments], [297, 11, 1])
        self.assertTrue(all(b.period < date(2025, 1, 1) for s in ind.segments for b in s.candidates))
        self.assertEqual(breaks.Study.model_validate_json(ind.model_dump_json()), ind)
