"""Real archive estimation and controlled failure-path checks. No invented response parameters."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np

from meridian.backfill.archive import read
from meridian.ingest.contracts import shift_month
from meridian.models.scenarios import Engine, Result, Spec, Unavailable
from meridian.models.scenarios.data import EXAMPLES, close
from meridian.models.scenarios.engine import sensitivity
from meridian.models.scenarios.model import (
    blocks,
    bootstrap,
    design,
    fit,
    paths,
    simulate,
    trajectories,
)


class ScenarioSpec(TestCase):
    def test_units_and_deny_extra_fields(self):
        raw = read(EXAMPLES)[1]
        self.assertEqual(Spec.model_validate(raw).pp, (0.5,))
        for fields in (
            {"variable": "payroll"},
            {"unit": "percent"},
            {"values": [False]},
            {"values": [float("nan")]},
            {"model_coefficient": 1},
            {"shocks": [0, 1]},
            {"kind": "path", "values": [1] * 5},
            {"horizon": 0},
            {"horizon": 5},
            {"horizon": True},
            {"name": "../file"},
            {"values": [1, 2]},
        ):
            self.assertRaises(ValueError, Spec.model_validate, {**raw, **fields})

    def test_block_indices_preserve_temporal_order(self):
        ix = blocks(np.random.default_rng(14), 80, 100, 4, 80)
        self.assertTrue(np.all(np.diff(ix.reshape(-1, 4), axis=1) == 1))
        self.assertTrue(ix.min() >= 0 and ix.max() < 80)


@skipUnless(
    Path("data/warehouse/CURRENT.json").exists() and Path("data/coverage/india/selected.json").exists(),
    "requires private approved snapshot",
)
class RealScenarios(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.e = Engine(tmp.name)
        cls.a = cls.e.archive
        cls.p = cls.e.panel
        cls.cfg = cls.a.cfg
        cls.specs = cls.e.examples()
        cls.outputs = [cls.e.run(s) for s in cls.specs]

    def test_alignment_and_normal_equations(self):
        x, y = design(self.p, 1)
        m = self.e.estimate
        self.assertEqual((x.shape, len(y)), ((102, 3), 102))
        self.assertEqual(self.p.quarters[-1], date(2026, 7, 1))
        self.assertAlmostEqual(x[-1, 1], self.a.monthly["payroll"][date(2026, 6, 1)])
        self.assertEqual(x[-1, 2], self.a.monthly["funds"][date(2026, 6, 1)])
        residual = y - (x @ np.array(m.coefficients[1:]) + m.intercept)
        standardized = (x - x.mean(0)) / x.std(0)
        np.testing.assert_allclose(
            standardized.T @ residual / len(y), m.penalty * x.std(0) * m.coefficients[1:], atol=1e-10
        )
        self.assertAlmostEqual(residual.mean(), 0)

    def test_zero_shock_matches_every_draw(self):
        r = self.outputs[0]
        for s in r.steps:
            self.assertEqual(s.baseline, s.scenario)
            self.assertTrue(all(v == 0 for v in s.delta_pp.model_dump().values()))

    def test_dynamic_response_and_units(self):
        impulse, held = self.outputs[1:3]
        self.assertEqual(impulse.bridge, held.bridge)
        self.assertEqual(impulse.steps[0], held.steps[0])
        m = impulse.estimate
        for i, row in enumerate(impulse.steps):
            self.assertAlmostEqual(row.delta_pp.point, 0.5 * m.funds * m.gdp**i)
            self.assertAlmostEqual(
                held.steps[i].delta_pp.point, 0.5 * m.funds * sum(m.gdp**j for j in range(i + 1))
            )
        other = self.e.run({**self.specs[1].model_dump(), "unit": "pp", "values": [0.5]})
        self.assertEqual(other.steps, impulse.steps)
        self.assertNotEqual(other.spec_id, impulse.spec_id)

    def test_delayed_and_custom_paths(self):
        delayed = self.outputs[3]
        self.assertEqual(delayed.steps[0].delta_pp.point, 0)
        self.assertNotEqual(delayed.steps[1].delta_pp.point, 0)
        self.assertTrue(all(s.baseline_funds_pct == s.scenario_funds_pct for s in delayed.steps))
        for row, value in zip(self.outputs[-1].steps, self.specs[-1].pp, strict=True):
            self.assertAlmostEqual(row.scenario_payroll_yoy - row.baseline_payroll_yoy, value)
        self.assertEqual(self.outputs[0].steps[-1].quarter, date(2027, 10, 1))
        self.assertEqual(self.outputs[0].steps[0].exposure_month, date(2026, 12, 1))

    def test_guardrails_and_bounds(self):
        raw = self.specs[1].model_dump()
        for changes in (
            {"values": [1000]},
            {"implementation": "2026-09-30"},
            {"implementation": "2026-12-01"},
            {"kind": "path", "values": [50, 25]},
            {"horizon": 1, "implementation": "2027-03-31"},
            {"kind": "path", "unit": "pp", "values": [-1, 0.78, 0, 0]},
        ):
            self.assertRaises(ValueError, self.e.run, {**raw, **changes})
        self.assertRaisesRegex(Unavailable, "India unavailable", self.e.run, {**raw, "economy": "IND"})
        self.assertEqual(self.e.status()["IND"]["status"], "unavailable")
        cap = self.e.bounds["funds"]
        self.assertAlmostEqual(cap.high_pp, np.quantile(np.diff(self.p.levels[:, 2]), 0.975))

    def test_future_rows_cannot_affect_holdout(self):
        q = self.a.dates[82]
        original = self.a.panel(q)
        # Drop every not-yet-eligible GDP and monthly input.
        restricted = {
            k: {d: v for d, v in history.items() if d < (q if k == "gdp" else shift_month(q, 2))}
            for k, history in self.a.monthly.items()
        }
        with patch.object(self.a, "monthly", restricted):
            prefix = self.a.panel(q)
        np.testing.assert_array_equal(prefix.levels, original.levels)
        self.assertEqual(prefix.anchor, original.anchor)
        coefficients = fit(prefix, self.cfg).coefficients
        held = simulate(prefix, coefficients, np.tile(prefix.anchor, (4, 1)))[0]
        scored = [t for t in self.e.trials if t.cutoff == close(q)]
        self.assertEqual(len(scored), 4)
        np.testing.assert_allclose(held[1:], [t.baseline.point for t in scored])
        self.assertTrue(all(t.estimate.last_target < q < t.quarter for t in scored))

    def test_expanding_counts_and_persistence(self):
        self.assertEqual([s.n for s in self.e.scores], [21, 20, 19, 18])
        for s in self.e.scores:
            rows = [r for r in self.e.trials if r.horizon == s.horizon]
            self.assertTrue(
                all(r.persistence == self.a.monthly["gdp"][r.estimate.last_target] for r in rows)
            )
            self.assertAlmostEqual(s.mae, fmean(abs(r.actual - r.baseline.point) for r in rows))
            self.assertAlmostEqual(
                s.coverage95, fmean(r.baseline.lower95 <= r.actual <= r.baseline.upper95 for r in rows)
            )

    def test_instability_or_scarce_data_abstains(self):
        self.assertRaises(Unavailable, self.a.panel, self.a.dates[80])
        for v in (0, float("nan")):
            matrix = self.p.levels.copy()
            matrix[:, 1] = v
            self.assertRaises(Unavailable, fit, replace(self.p, levels=matrix), self.cfg)
        self.assertRaises(Unavailable, fit, self.p, {**self.cfg, "max_vif": 1.01})
        with patch.object(self.e, "reason", "invalid regression"):
            self.assertRaises(Unavailable, self.e.run, self.specs[0])
            self.assertEqual(self.e.status()["USA"]["status"], "unavailable")

    def test_determinism_nested_intervals_and_bounded_work(self):
        s = self.specs[2]
        base, changed, _ = paths(self.p, s, self.cfg)
        args = (self.p, self.e.estimate, base, changed, self.cfg["bootstrap"])
        self.assertEqual(trajectories(*args), trajectories(*args))
        for row in self.outputs[2].steps:
            for r in (row.baseline, row.scenario, row.delta_pp):
                self.assertLessEqual(r.lower95, r.lower80)
                self.assertLessEqual(r.upper80, r.upper95)
        for setting in ({"draws": 1000000}, {"block": 0}, {"block": 13}):
            self.assertRaises(
                ValueError, bootstrap, self.p, self.e.estimate, {**self.cfg["bootstrap"], **setting}, 4
            )
        self.assertRaises(ValueError, simulate, self.p, self.e.estimate.coefficients, np.ones((5, 2)))

    def test_lag_and_magnitude(self):
        checks = sensitivity(self.p, self.cfg)
        for lag in ("1", "2"):
            d = checks[lag]["delta_pp"]
            np.testing.assert_allclose(np.array(d["funds +0.25"]) * 2, d["funds +0.50"], atol=1e-12)
        self.assertEqual(checks["2"]["delta_pp"]["funds +0.50"][0], 0)

    def test_persistence_and_serialization(self):
        r = self.outputs[0]
        self.assertEqual(Result.model_validate_json(r.model_dump_json()), r)
        self.assertEqual(self.e.run(self.specs[0]), r)
        self.assertTrue((self.e.root / "inputs" / (r.spec_id + ".json")).exists())
        self.assertTrue((self.e.root / "outputs" / (r.run_id + ".json")).exists())
        with TemporaryDirectory() as tmp, patch.object(self.e, "root", Path(tmp)):
            self.e.run(self.specs[0])
            path = Path(tmp) / "outputs" / (r.run_id + ".json")
            path.write_bytes(path.read_bytes().replace(b"conditional_research_scenario", b"corrupt"))
            self.assertRaises(ValueError, self.e.run, self.specs[0])
