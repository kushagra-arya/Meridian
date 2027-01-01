"""Synthetic calendar checks. All training and inference use the private reviewed archive."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from meridian.ingest.contracts import shift_month
from meridian.models.forecast import Disabled, Engine
from meridian.models.forecast.contracts import TARGETS, Prediction, Study
from meridian.models.forecast.engine import load
from meridian.models.forecast.estimators import fit, predict
from meridian.models.forecast.evaluation import calibrate, select, split_dates
from meridian.models.forecast.panel import features, transform


class SyntheticForecastCalendar(TestCase):
    def test_missing_and_nonpositive_bases(self):
        t = date(2024, 1, 1)
        y = {t: Decimal(100), shift_month(t, 12): Decimal(105), shift_month(t, 14): Decimal(110)}
        self.assertEqual(transform(y, "YoY"), {shift_month(t, 12): 5})
        y[t] = Decimal(0)
        self.assertEqual(transform(y, "YoY"), {})
        self.assertEqual(transform({t: Decimal("4.5")}, "level")[t], 4.5)
        self.assertRaises(ValueError, transform, y, "MoM")

    def test_exact_months_and_base_effect(self):
        o = date(2026, 1, 1)
        y = {shift_month(o, i): float(i) for i in range(-12, 8)}
        levels = {shift_month(o, i): Decimal(100 + i) for i in range(-12, 8)}
        x = features(y, levels, o, 6, index=True)
        self.assertEqual(x[:5], (-1.0, 1.0, 1.0, 4.5, -5.0))
        self.assertAlmostEqual(x[-1], 100 * (99 / 94 - 1) + 1)
        for t in list(y):
            if t >= o:
                y[t] = 10000.0
                levels[t] = Decimal(7000)
        self.assertEqual(features(y, levels, o, 6, index=True), x)
        del y[shift_month(o, -7)]
        self.assertIsNone(features(y, levels, o, 6, index=True))

    def test_absent_calendar_inputs(self):
        o = date(2026, 1, 1)
        y = {shift_month(o, i): float(i) for i in range(-12, 0)}
        self.assertIsNone(features(y, {}, o, 3, index=True))
        self.assertEqual(len(features(y, {}, o, 3, index=False)), 5)
        self.assertRaises(ValueError, features, y, {}, o, -1, index=False)


@skipUnless(
    Path("data/warehouse/CURRENT.json").exists() and Path("data/coverage/india/selected.json").exists(),
    "requires approved private archive",
)
class RealMonthlyForecasts(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.e = Engine(temp.name)
        cls.studies = {(n, h): cls.e.backtest(n, h) for n in TARGETS for h in (1, 3, 6)}
        cls.issues = {n: cls.e.forecast(n) for n in TARGETS}

    def test_registry_and_definitions(self):
        self.assertEqual(len(self.studies), 12)
        for s in self.studies.values():
            self.assertEqual(s.registry.vintage, "READY_PSEUDO_REALTIME")
            self.assertEqual(s.registry.frequency, "M")
            self.assertEqual(s.registry.availability, "local_first_seen")
            self.assertEqual(len(s.registry.snapshot_id), 64)
            self.assertGreaterEqual(s.results[s.champion].n, 24)
        self.assertEqual(self.studies["usa_unemployment", 1].registry.unit, "% labour force")
        self.assertEqual(self.studies["ind_cpi", 1].registry.break_month, date(2025, 1, 1))
        self.assertEqual(
            self.studies["usa_cpi", 3].registry.missing, (date(2025, 10, 1), date(2026, 10, 1))
        )
        self.assertEqual(self.studies["usa_ip", 6].registry.adjustment, "SA")

    def test_chronological_separation_and_embargo(self):
        for s in self.studies.values():
            val, cal, test = (
                [r for r in s.rows if r.split == k] for k in ("validation", "calibration", "test")
            )
            self.assertLessEqual(val[-1].target, cal[0].last_known)
            self.assertLessEqual(cal[-1].target, test[0].last_known)
            self.assertTrue(all(r.known_n >= s.registry.train_min for r in test))
            for r in s.rows:
                self.assertEqual(r.target, shift_month(r.origin, s.horizon))
                self.assertEqual(r.last_known, shift_month(r.origin, -1))
                self.assertLessEqual(r.last_training_label, r.last_known)
                self.assertEqual(r.series_type, "meridian_backtest")
        config = self.e.cfg
        bad = {**config, "splits": {"USA": {**config["splits"]["USA"], "test_start": "2022-01-01"}}}
        self.assertRaises(ValueError, split_dates, bad, self.studies["usa_ip", 1].registry)

    def test_exclude_unreleased_labels_from_all_features(self):
        d = self.e.data("usa_ip", 6)
        t = date(2020, 2, 1)
        w = d.window(t, 96)
        self.assertEqual(w.target, date(2020, 8, 1))
        self.assertTrue(
            all(pair.target < t and pair.target == shift_month(pair.origin, 6) for pair in w.pairs)
        )
        # Removing the entire future must leave the fitted design byte-for-byte equivalent.
        truncated = type(d)(
            d.registry,
            {k: v for k, v in d.y.items() if k < t},
            {k: v for k, v in d.levels.items() if k < t},
            6,
        )
        self.assertEqual(w, truncated.window(t, 96))
        model = fit(w, "elastic_net", self.e.cfg["selection"], self.e.cfg["seed"])
        for j, mean in enumerate(model.centers):
            self.assertAlmostEqual(mean, fmean(p.x[j] for p in w.pairs))

    def test_champion_excludes_test_and_residuals(self):
        for s in self.studies.values():
            validate = [r for r in s.rows if r.split == "validation"]
            calibration = [r for r in s.rows if r.split == "calibration"]
            self.assertEqual(select(validate, s.parameters), (s.champion, s.selection))
            self.assertEqual(
                s.calibration, calibrate(calibration, s.champion, s.parameters["min_calibration"])
            )
            self.assertRaises(ValueError, select, s.rows, s.parameters)
            self.assertRaises(
                ValueError, calibrate, s.rows, s.champion, s.parameters["min_calibration"]
            )
            self.assertEqual(s.results["persistence"].skill, 0)
            self.assertIsNone(s.results["persistence"].direction)

    def test_baselines_direct_targets_and_means(self):
        for (name, h), study in self.studies.items():
            data = self.e.data(name, h)
            for row in study.rows:
                self.assertEqual(row.actual, data.y[row.target])
                self.assertEqual(row.predictions["persistence"], data.y[row.last_known])
                self.assertAlmostEqual(
                    row.predictions["seasonal_naive"], data.y[shift_month(row.target, -12)]
                )
                self.assertAlmostEqual(
                    row.predictions["mean"], fmean(v for t, v in data.y.items() if t <= row.last_known)
                )

    def test_scarce_history_and_disabled_targets(self):
        d = self.e.data("ind_cpi", 6)
        self.assertRaises(Disabled, d.window, date(2016, 1, 1), 120)
        self.assertNotIn("lightgbm", self.studies["ind_cpi", 6].selection)
        self.assertIn("lightgbm", self.studies["usa_ip", 3].selection)
        for invalid in ("ind_ip", "ind_unemployment", "usa_gdp", "next_gdp", "CHN", "imf"):
            self.assertRaises(Disabled, self.e.forecast, invalid)
        self.assertRaises(Disabled, self.e.backtest, "usa_cpi", 2)
        self.assertRaises(Disabled, self.e.backtest, "usa_cpi", True)
        self.assertRaises(Disabled, self.e.train, "usa_cpi", 1)
        self.assertFalse(self.issues["usa_cpi"].forecasts)
        self.assertEqual(len(self.issues["usa_cpi"].withheld), 3)

    def test_forecast_dates_bounds_and_type(self):
        for name, seq in self.issues.items():
            for pred in seq.forecasts:
                self.assertEqual(pred.series_type, "meridian_forecast")
                self.assertEqual(pred.training_end, date(2026, 11, 1))
                self.assertEqual(pred.target, shift_month(pred.cutoff, pred.horizon))
                self.assertEqual(pred.target.year, 2027)
                self.assertLessEqual(pred.range80[0], pred.point)
                self.assertLessEqual(pred.point, pred.range80[1])
                if name == "ind_cpi":
                    self.assertEqual(pred.calibration_n, 24)
                    self.assertIsNone(pred.range95)
                else:
                    self.assertEqual(pred.calibration_n, 42)
                    self.assertLessEqual(pred.range95[0], pred.range80[0])
                    self.assertGreaterEqual(pred.range95[1], pred.range80[1])
                if name == "usa_unemployment":
                    self.assertTrue(any("Experimental" in s for s in pred.warnings))
                    self.assertGreaterEqual(pred.range95[0], 0)
        pred = self.issues["usa_ip"].forecasts[0].model_dump()
        pred["range95"] = (pred["point"], pred["point"])
        self.assertRaises(ValueError, Prediction.model_validate, pred)

    def test_interval_diagnostics(self):
        for study in self.studies.values():
            test = [r for r in study.rows if r.split == "test"]
            for band, diag in zip(study.calibration, study.coverage, strict=True):
                if band.radius is None:
                    self.assertEqual(diag.issued, 0)
                    self.assertIsNone(diag.coverage)
                    continue
                bounds = [
                    band.bounds(r.predictions[study.champion], rate=study.registry.transform == "level")
                    for r in test
                ]
                self.assertAlmostEqual(
                    diag.coverage,
                    fmean(a <= r.actual <= b for (a, b), r in zip(bounds, test, strict=True)),
                )
                self.assertAlmostEqual(diag.mean_width, fmean(b - a for a, b in bounds))

    def test_json_roundtrip_and_deterministic_fits(self):
        for name in ("usa_ip", "usa_unemployment", "ind_cpi"):
            for r in self.issues[name].forecasts:
                fit_record = load(self.e.root, "fits", r.artifact_id)
                study = load(self.e.root, "studies", r.study_id)
                self.assertEqual(Study.model_validate_json(study.model_dump_json()), study)
                self.assertEqual(load(self.e.root, "issues", r.forecast_id), r)
                w = self.e.data(name, r.horizon).live_window()
                self.assertAlmostEqual(predict(fit_record.fitted, w), r.point)
                again = fit(w, r.champion, self.e.cfg["selection"], study.seed)
                self.assertAlmostEqual(predict(again, w), r.point, places=11)

    def test_restart_reuses_and_checksum_rejects_corruption(self):
        with (
            patch("meridian.models.forecast.engine.evaluate", side_effect=AssertionError("replayed")),
            patch("meridian.models.forecast.engine.fit", side_effect=AssertionError("refitted")),
        ):
            other = Engine(self.e.root)
            for action in ("train", "backtest", "forecast"):
                self.assertFalse(other.changed("usa_ip", 1, action))
            self.assertEqual(other.forecast("usa_ip"), self.issues["usa_ip"])
        with TemporaryDirectory() as tmp:
            key = self.issues["usa_ip"].forecasts[0].forecast_id
            path = Path("issues") / (key + ".json")
            (Path(tmp) / path).parent.mkdir()
            (Path(tmp) / path).write_bytes(
                (self.e.root / path).read_bytes().replace(b"usa_ip", b"wrong")
            )
            self.assertRaises(ValueError, load, Path(tmp), "issues", key)
            self.assertRaises(ValueError, load, Path(tmp), "issues", "../bad")
