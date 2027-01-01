"""No model is fitted to a fixture. Synthetic checks cover calendar masks and missing slots only."""

from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime
from math import sqrt
from pathlib import Path
from statistics import fmean, pstdev
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from meridian.ingest.contracts import shift_month
from meridian.models.nowcast import Engine, Unavailable, change_between
from meridian.models.nowcast.bridge import predict, train
from meridian.models.nowcast.contracts import MODELS, Artifact, Design, Nowcast
from meridian.models.nowcast.metrics import bands, diagnostic, prior_errors, score
from meridian.models.nowcast.panel import examples, extract, quarter_start, signal, yoy


class SyntheticCalendar(TestCase):
    def test_month_stage_mask_and_qtd_mean(self):
        q = date(2020, 1, 1)
        pay = {shift_month(q, i): 100 for i in (-13, -12, -11, -10)}
        pay.update(
            {shift_month(q, i): v for i, v in zip((-1, 0, 1, 2), (99, 101, 103, 900), strict=True)}
        )
        one, two, three = [signal(q, s, {}, pay) for s in (1, 2, 3)]
        self.assertEqual(one.payroll_mask, (False, False, False))
        self.assertEqual(one.payroll_period, date(2019, 12, 1))
        self.assertIsNone(one.qtd_mean_payroll_yoy)
        self.assertEqual(two.payroll_mask, (True, False, False))
        self.assertEqual(three.payroll_mask, (True, True, False))
        self.assertAlmostEqual(three.qtd_mean_payroll_yoy, 2)
        pay[shift_month(q, 2)] = 1
        self.assertEqual(three, signal(q, 3, {}, pay))
        del pay[shift_month(q, 1)]
        self.assertIsNone(signal(q, 3, {}, pay).payroll_yoy)

    def test_denominators_and_quarter_labels(self):
        for first in (0, -1, None):
            self.assertIsNone(yoy({date(2020, 1, 1): first, date(2021, 1, 1): 110}, date(2021, 1, 1)))
        self.assertRaises(Unavailable, quarter_start, "2026-02-01")
        self.assertRaises(Unavailable, quarter_start, datetime(2026, 1, 1, tzinfo=UTC))

    def test_future_quarter_and_missing_label_never_train(self):
        q = date(2025, 4, 1)
        gdp = {shift_month(q, i): 100 + i for i in range(-30, 10, 3)}
        pay = {shift_month(q, i): 100 + i for i in range(-48, 10)}
        gdp[shift_month(q, -6)] = None
        rows = examples(q, 2, gdp, pay)
        self.assertTrue(rows)
        self.assertTrue(all(r.quarter < q and r.quarter != shift_month(q, -6) for r in rows))
        self.assertEqual(rows, examples(q, 2, {**gdp, q: 9000}, pay))


@skipUnless(
    Path("data/coverage/us/evaluation.json").exists() and Path("data/warehouse/CURRENT.json").exists(),
    "requires reviewed private US archive",
)
class ArchivedNowcast(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.engine = Engine(cls.temp.name)
        cls.panel = cls.engine.panel
        cls.rows, cls.key = cls.engine.backtest()
        cls.design = cls.panel.design("USA", "2026-07-01", "2026-09-30")
        cls.current = [cls.engine.infer("USA", cls.panel.current, d) for d in cls.panel.live["cuts"]]

    def test_screen_and_heldout_counts(self):
        self.assertEqual(Counter(r.stage for r in self.rows), {1: 17, 2: 18, 3: 19})
        test = [r for r in self.rows if r.split == "holdout"]
        self.assertEqual(Counter(r.stage for r in test), {1: 12, 2: 13, 3: 14})
        self.assertEqual(len({r.actual.quarter for r in test}), 14)
        self.assertEqual(len(self.engine.skipped), 3)
        self.assertTrue(all(r.training_n >= 60 and r.cutoff < r.actual.publication for r in self.rows))

    def test_cutoffs_and_missing_predictors(self):
        for q, dt in (
            ("2025-10-01", "2025-10-31"),
            ("2025-10-01", "2025-11-30"),
            ("2026-01-01", "2026-01-31"),
            ("2026-07-01", "2026-10-29"),
            ("2026-07-01", "2026-10-01"),
            ("2026-10-01", "2026-12-27"),
            ("2026-10-01", datetime(2026, 12, 26, tzinfo=UTC)),
        ):
            self.assertRaises(Unavailable, self.engine.infer, "USA", q, dt)
        # The ISO date parser rejects malformed day strings before eligibility checks.
        self.assertRaisesRegex(
            ValueError,
            "Invalid isoformat",
            self.engine.infer,
            "USA",
            "2026-10-01",
            "2026-12-26T10:00:00Z",
        )
        self.assertRaisesRegex(
            Unavailable, "9, 10, 10", self.engine.infer, "IND", "2026-10-01", "2026-12-26"
        )
        self.assertRaises(Unavailable, self.engine.infer, "USA", "2026-10-01", "2026-12-26", "other")
        model = train(self.design, "ridge", 0.1)
        self.assertRaises(
            Unavailable, predict, model, self.design.features.model_copy(update={"payroll_yoy": None})
        )

    def test_first_release_is_not_revision(self):
        q = date(2026, 7, 1)
        self.assertRaises(Unavailable, self.panel.outcome, q, known_by=date(2026, 10, 28))
        y = self.panel.outcome(q, known_by=date(2026, 10, 29))
        self.assertAlmostEqual(y.value, 100 * (24611.077 / 24112.966 - 1))
        self.assertNotAlmostEqual(y.value, self.current[-1].features.gdp_yoy)
        self.assertEqual(self.rows[0].actual.units, "Billions of Chained 2012 Dollars")
        self.assertEqual(y.units, "Billions of Chained 2017 Dollars")

    def test_vintage_and_time_guards(self):
        cut = self.design.cutoff
        x = self.panel.research.vintage("PAYEMS", cut)
        self.assertRaises(ValueError, extract, x, "PAYEMS", date(2026, 8, 31))
        bad = replace(x, rows=(*x.rows[:-1], replace(x.rows[-1], period_end=date(2027, 1, 1))))
        self.assertRaises(ValueError, extract, bad, "PAYEMS", cut)
        raw = self.design.model_dump()
        raw["training"][-1]["quarter"] = self.design.quarter
        self.assertRaises(ValueError, Design.model_validate, raw)
        self.assertTrue(
            all(
                x.features.gdp_period < x.quarter
                and x.features.payroll_period < shift_month(x.quarter, self.design.stage - 1)
                for x in self.design.training
            )
        )

    def test_training_only_transforms_and_determinism(self):
        d = self.design
        alternate = d.model_copy(update={"features": self.current[-1].features})
        for method in MODELS:
            fit = train(d, method, 0.1)
            self.assertEqual(fit, train(d, method, 0.1))
            self.assertEqual(fit, train(alternate, method, 0.1))
            if method in ("ridge", "pca_ridge"):
                for i, field in enumerate(fit.names):
                    v = [getattr(x.features, field) for x in d.training]
                    self.assertAlmostEqual(fmean(v), fit.centers[i])
                    self.assertAlmostEqual(pstdev(v), fit.scales[i])
        pca = train(d, "pca_ridge", 0.1)
        self.assertAlmostEqual(sum(v * v for v in pca.pc_loadings), 1)
        self.assertTrue(0.5 <= pca.explained_fraction <= 1)

    def test_ridge_normal_equations(self):
        d = self.design
        m = train(d, "ridge", 0.1)
        effects = [(predict(m, r.features), r.target) for r in d.training]
        self.assertAlmostEqual(fmean(pred - y for (pred, _), y in effects), 0)
        for i, b in enumerate(m.weights):
            gradient = (
                fmean((pred - y) * xs[i].standardized_value for (pred, xs), y in effects) + 0.1 * b
            )
            self.assertAlmostEqual(gradient, 0, places=10)

    def test_baselines_on_identical_origins(self):
        d = self.design
        result = self.rows[-1]
        self.assertEqual(result.estimates["persistence"], d.features.gdp_yoy)
        self.assertAlmostEqual(result.estimates["average"], fmean(r.target for r in d.training))
        for r in self.rows:
            self.assertEqual(set(r.estimates), set(MODELS))
            if r.stage <= 2:
                self.assertAlmostEqual(r.estimates["qtd_ridge"], r.estimates["ridge"])

    def test_no_future_errors_or_metrics(self):
        for row in self.rows:
            run = self.engine.load_run(row.run_id)
            allowed = prior_errors(self.rows, run.stage, run.quarter, run.cutoff)
            self.assertEqual(run.calibration_quarters, tuple(x.actual.quarter for x in allowed))
            self.assertTrue(
                all(x.actual.publication <= run.cutoff and x.stage == run.stage for x in allowed)
            )
            self.assertEqual(
                run.evaluated_metrics, score([x for x in allowed if x.split == "holdout"], "ridge")
            )
        self.assertIsNone(self.engine.load_run(self.rows[0].run_id).evaluated_metrics)
        # The 2025 Q3 initial estimate came late, in December.
        previous = prior_errors(self.rows, 2, date(2025, 10, 1), date(2025, 11, 30))
        self.assertNotIn(date(2025, 7, 1), [r.actual.quarter for r in previous])

    def test_calibration_thresholds_and_nesting(self):
        errors = [r for r in self.rows if r.stage == 3]
        policy = self.panel.cfg["calibration_minimum"]
        self.assertIsNone(bands(2, errors[:8], policy)[0].lower)
        self.assertIsNone(bands(2, errors[:18], policy)[1].upper)
        a, b = self.current[-1].intervals
        self.assertLessEqual(b.lower, a.lower)
        self.assertGreaterEqual(b.upper, a.upper)
        self.assertAlmostEqual(
            b.upper - self.current[-1].point,
            max(abs(r.estimates["ridge"] - r.actual.value) for r in errors),
        )
        self.assertEqual(diagnostic(errors, 1), (0, None, None))

    def test_metric_arithmetic_and_sign(self):
        group = [r for r in self.rows if r.stage == 1 and r.split == "holdout"]
        s = score(group, "ridge")
        errors = [x.estimates["ridge"] - x.actual.value for x in group]
        self.assertAlmostEqual(s.bias, sum(errors) / len(group))
        self.assertAlmostEqual(s.rmse, sqrt(sum(x * x for x in errors) / len(group)))
        self.assertAlmostEqual(s.mae, sum(map(abs, errors)) / len(group))
        self.assertLess(s.mae_skill_persistence, 0)
        self.assertEqual(score(group, "persistence").mae_skill_persistence, 0)
        self.assertRaises(ValueError, score, self.rows, "ridge")

    def test_artifact_and_inference_roundtrip(self):
        result = self.current[-1]
        artifact = self.engine.load_artifact(result.artifact_id)
        self.assertEqual(artifact, Artifact.model_validate_json(artifact.model_dump_json()))
        self.assertEqual(result, Nowcast.model_validate_json(result.model_dump_json()))
        self.assertEqual(result.point, predict(artifact.fit, result.features)[0])
        self.assertEqual(result.training_cutoff, date(2026, 9, 30))
        self.assertEqual(result.training_end, date(2026, 4, 1))
        self.assertEqual(result.features.payroll_period, date(2026, 11, 1))
        self.assertEqual(result.training_n, 89)
        self.assertAlmostEqual(
            result.point, result.intercept + sum(f.contribution_pp for f in result.influences)
        )
        self.assertRaises(ValueError, self.engine.load_run, "../not-a-key")

    def test_changed_run_and_same_input_cache(self):
        a, b = self.current[-2:]
        diff = change_between(a, b)
        self.assertTrue(diff["stage_changed"] and diff["fit_changed"])
        self.assertIn("payroll_period", diff["input_changes"])
        self.assertAlmostEqual(
            diff["point_change_pp"],
            diff["intercept_change_pp"] + sum(diff["contribution_changes_pp"].values()),
        )
        self.assertRaises(ValueError, change_between, b, a)
        with patch(
            "meridian.models.nowcast.engine.predict", side_effect=AssertionError("unexpected repeat")
        ):
            restart = Engine(self.temp.name)
            self.assertEqual(restart.infer("USA", b.quarter, b.cutoff), b)
            self.assertEqual(restart.backtest()[1], self.key)
            self.assertEqual(restart.timeline("USA", b.quarter), self.current)

    def test_detect_corrupt_copy(self):
        with TemporaryDirectory() as tmp:
            run = self.current[-1]
            path = Path("runs") / (run.run_id + ".json")
            target = Path(tmp) / path
            target.parent.mkdir()
            target.write_bytes((self.engine.root / path).read_bytes().replace(b"GDPC1", b"XXXXX"))
            with patch.object(self.engine, "root", Path(tmp)):
                self.assertRaises(ValueError, self.engine.load_run, run.run_id)
