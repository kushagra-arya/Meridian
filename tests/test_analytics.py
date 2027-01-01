"""Synthetic edge cases and separately identified checks on the real local research snapshot."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase, skipUnless

from meridian.analytics import (
    Definition,
    Reading,
    Research,
    Series,
    base100,
    rolling,
    rolling_correlation,
    summarize,
)
from meridian.analytics.reader import _context, forecast_revisions
from meridian.analytics.research import Cell, _panels
from meridian.analytics.supplements import IDS, growth
from meridian.ingest.contracts import period, shift_month


def fixture(values, *, frequency="M", kind="index", partial=(), omit=(), **overrides):
    """Synthetic levels or rates. None means explicit missing. Omit removes whole slots."""
    d = Definition(
        "test.USA.x",
        "USA",
        "test",
        "x",
        "fixture",
        "x",
        frequency,
        "index",
        "index",
        kind,
        "calendar",
        "constant",
        "2020",
        "SA",
        None,
        0,
        "native",
        "1",
        None,
        "d",
        "c",
        "test",
        "",
        "",
        "fixture",
        65,
    )
    d = replace(d, **overrides)
    rows = []
    for i, v in enumerate(values):
        if i in omit:
            continue
        t = shift_month(date(2020, 1, 1), {"M": 1, "Q": 3, "A": 12}[frequency] * i)
        status = "missing" if v is None else "published"
        rows.append(
            Reading(
                t,
                period(t, frequency)[1],
                str(t),
                None if v is None else Decimal(str(v)),
                status,
                status,
                str(i),
                "2025-01-01T00:00:00Z",
                "local_first_seen",
                "timestamp",
                is_partial=i in partial,
            )
        )
    context = _context(d, rows, "snapshot", None, date(2025, 1, 1))
    return Series(context, tuple(rows), len(rows))


def summary(s):
    return summarize(s, window=4, minimum=2, trend_periods=2)


class SyntheticAnalytics(TestCase):
    def test_exact_growth_and_quarterly_rates(self):
        s = fixture([100, 111, 105, 100, 120], frequency="Q")
        qoq, yoy = summary(s).changes
        self.assertEqual((qoq.method, qoq.value, qoq.unit), ("qoq", 20, "%"))
        self.assertEqual((yoy.method, yoy.value), ("yoy", 20))
        self.assertEqual(next(iter(growth(s.rows, "yoy", "Q"))).value, 20)
        for denominator in (0, -1, None):
            self.assertFalse(summary(fixture([denominator, 100])).changes)

    def test_rates_in_percentage_points(self):
        for kind in ("percent_change", "percent_rate", "percent_of_gdp"):
            c = summary(fixture([4, 5], kind=kind)).changes[0]
            self.assertEqual((c.value, c.unit), (1, "percentage points"))
        self.assertEqual(
            summary(fixture([-2, 3], kind="signed_level", canonical_unit="USD")).changes[0].value, 5
        )

    def test_volatility_uses_adjacent_changes(self):
        v = summary(fixture([3, 4, 6, 9], kind="percent_rate")).volatility
        self.assertEqual((v.pairs, v.change_unit, v.change_sd), (3, "percentage points", 1))
        self.assertIsNone(summary(fixture([1, 2, None, 4])).volatility.change_sd)

    def test_summary_does_not_join_incompatible_vintages(self):
        s = fixture([1, 2, 3])
        last = replace(s.rows[-1], source_release_id="other")
        result = summary(
            replace(s, rows=(*s.rows[:-1], last), context=replace(s.context, latest_valid=last))
        )
        self.assertIsNone(result.previous)
        self.assertFalse(result.changes)
        self.assertIsNone(result.direction)

    def test_missing_and_partial_periods(self):
        for s in (
            fixture([1, None, 3]),
            fixture([1, 2, 3], partial=(1,)),
            fixture([1, 2, 3], omit=(1,)),
        ):
            self.assertFalse(summary(s).changes)
            self.assertIsNone(summary(s).previous)
            self.assertIsNone(rolling(s, window=2, minimum=2).rows[-1].mean)
        s = summary(fixture([1, 2, 300, None], partial=(2,)))
        self.assertEqual((s.partial, s.missing, s.context.latest_valid.value), (1, 1, 2))
        self.assertEqual(s.context.latest_period, date(2020, 4, 1))
        self.assertEqual(s.context.freshness, "stale")
        self.assertIsNone(summary(fixture([None])).statistic)

    def test_trailing_only_midrank_ties_and_sample_sd(self):
        s = fixture([1, 2, 3, 400])
        r = rolling(s, window=3, minimum=3).rows[2]
        self.assertEqual((r.mean, r.sample_sd, r.z_score, r.n), (2, 1, 1, 3))
        self.assertEqual(r, rolling(fixture([1, 2, 3]), window=3, minimum=3).rows[-1])
        flat = summary(fixture([3, 3, 3]))
        self.assertEqual(flat.direction, "flat")
        self.assertEqual(flat.statistic.percentile, 50)
        self.assertIsNone(flat.statistic.z_score)
        self.assertRaises(ValueError, rolling, s, window=3, minimum=4)
        self.assertRaises(ValueError, rolling, replace(s, rows=s.rows[1:]), window=3, minimum=2)

    def test_correlation_exact_alignment_and_lag_sign(self):
        x = fixture([2, 7, 3, 9, 8], kind="percent_change")
        y = fixture([0, 4, 14, 6, 18], kind="percent_rate")
        r = rolling_correlation(x, y, lag=1, window=4, minimum=4).rows[-1]
        self.assertAlmostEqual(r.coefficient, 1)
        self.assertEqual(r.n, 4)
        sparse = fixture([2, 7, 3, 9, 8], kind="percent_change", omit=(2,))
        r = rolling_correlation(sparse, y, lag=1, window=4, minimum=4).rows[-1]
        self.assertEqual(r.n, 3)
        self.assertIsNone(r.coefficient)
        self.assertRaises(ValueError, rolling_correlation, x, y, window=4, minimum=3, lag=-1)
        flat = fixture([3] * 5, kind="percent_rate")
        self.assertIsNone(rolling_correlation(flat, y, window=4, minimum=3).rows[-1].coefficient)

    def test_alignment_rejects_mixed_calendar_frequency_cutoff_and_levels(self):
        x = fixture([1, 2, 3], kind="percent_change")
        for bad in (
            fixture([1, 2, 3]),
            fixture([1, 2, 3], frequency="Q", kind="percent_rate"),
            fixture([1, 2, 3], period_convention="April/March", kind="percent_rate"),
            replace(x, context=replace(x.context, as_of="2022-01-01")),
            replace(x, context=replace(x.context, snapshot_id="other")),
        ):
            self.assertRaises(ValueError, rolling_correlation, x, bad, window=3, minimum=3)

    def test_rebase_common_positive_start_no_fill(self):
        a, b = fixture([20, 30, 40]), fixture([10, None, 15])
        path = base100(a, b, start="2020-01-01")
        self.assertEqual(path.rows[1][1], (150, None))
        self.assertEqual(path.rows[2][1], (200, 150))
        self.assertRaises(ValueError, base100, a, b, start="2020-02-01")
        for s in (fixture([0, 1]), fixture([1, -1]), fixture([2, 4], kind="percent_rate")):
            self.assertRaises(ValueError, base100, s, start="2020-01-01")

    def test_panel_guards_for_economic_definitions(self):
        a = fixture([1])
        for fields in (
            {"base_year": "2015"},
            {"price_basis": "PPP"},
            {"scale": 3},
            {"period_convention": "April/March"},
            {"seasonal_adjustment": "NSA"},
            {"currency": "INR"},
            {"canonical_unit": "percentage points"},
        ):
            b = fixture([1], **fields)
            groups, _ = _panels([Cell(s.context, s.rows[0]) for s in (a, b)])
            self.assertEqual(len(groups), 2)

    def test_external_edition_isolation(self):
        s = fixture([3], frequency="A")
        x = replace(
            s.rows[0],
            record_class="projection",
            status="projected",
            source_release_id="A",
            source_published_at="2019-01-01T00:00:00Z",
        )
        y = replace(
            x, source_release_id="B", source_published_at="2019-02-01T00:00:00Z", value=Decimal("2.5")
        )
        self.assertRaises(ValueError, rolling, replace(s, rows=(x,)), window=3, minimum=2)
        self.assertFalse(forecast_revisions([x, replace(y, record_class="forward_estimate")]))
        self.assertEqual(forecast_revisions([x, y])[0]["change_pp"], Decimal("-0.5"))
        self.assertRaises(ValueError, forecast_revisions, [x, x])
        self.assertRaises(ValueError, forecast_revisions, [x, replace(y, period_end=date(2021, 1, 1))])


@skipUnless(Path("data/warehouse/CURRENT.json").exists(), "private warehouse required")
class RealAnalytics(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = Research(archive=True)  # Reproduce the historical comparison audit.

    def test_query_bounds_identity_and_paging(self):
        fn = self.a.series
        sid = "fred.USA.cpi_headline"
        x = fn("USA", sid, limit=2, snapshot_id=self.a.snapshot_id)
        y = fn("USA", sid, limit=2, offset=x.next_offset)
        self.assertLess(x.rows[-1].period_start, y.rows[0].period_start)
        self.assertEqual(x.context.latest_valid, y.context.latest_valid)
        for opts in (
            {"limit": 0},
            {"limit": True},
            {"limit": 501},
            {"offset": -1},
            {"start": "2025-01-01", "end": "2024-01-01"},
            {"snapshot_id": "../x"},
            {"frequency": "Q"},
            {"as_of": "2026-01-01T09:00:00"},
            {"transformation": "qoq"},
        ):
            self.assertRaises(ValueError, fn, "USA", sid, **opts)
        self.assertRaises(ValueError, fn, "USA", sid + "' OR TRUE --")
        self.assertRaises(ValueError, fn, "IND", sid)
        self.assertRaises(ValueError, fn, "USA", "fred.USA.unemployment", transformation="yoy")

    def test_cutoff_visibility_native_and_derived(self):
        sid = "alfred.USA.real_gdp"

        def rows(t, suffix=""):
            return self.a.series(
                "USA", sid + suffix, as_of=t, start="2026-07-01", end="2026-07-01"
            ).rows

        self.assertFalse(rows("2026-10-28"))
        self.assertFalse(rows("2026-10-29T23:59:59Z"))
        self.assertEqual(rows("2026-10-29")[0].value, Decimal("24611.077"))
        self.assertEqual(rows("2026-11-30")[0].value, Decimal("24665.201"))
        self.assertFalse(rows("2026-10-29", ".yoy"))
        self.assertEqual(rows("2026-11-30", ".yoy")[0].source_release_id, "2026-11-30")
        self.assertFalse(self.a.series("USA", "fred.USA.real_gdp.yoy", as_of="2020-01-01").rows)
        self.assertFalse(
            self.a.series("USA", "fred.USA.real_gdp", as_of="2020-01-01").context.latest_valid
        )

    def test_derived_gap_and_partial_coverage(self):
        s = self.a.series(
            "USA", "fred.USA.cpi_headline", transformation="mom", start="2025-10-01", end="2025-11-01"
        )
        self.assertFalse(s.rows)
        mean = self.a.series("USA", "fred.USA.treasury_10y", transformation="monthly_mean")
        self.assertTrue(any(r.is_partial and r.valid_days < r.expected_days for r in mean.rows))
        self.assertFalse(mean.context.latest_valid.is_partial)

    def test_edition_cutoff_fiscal_and_history(self):
        o = self.a.outlook("IND", "real_gdp_growth", start_year=2026, end_year=2026)
        self.assertEqual(o.rows[0].period_end, date(2027, 3, 31))
        self.assertEqual(o.rows[0].record_class, "projection")
        self.assertFalse(self.a.outlook("IND", "real_gdp_growth", as_of="2026-10-13T01:59:59Z").rows)
        self.assertFalse(self.a.series("IND", "imf.IND.real_gdp_growth", start="2026-04-01").rows)
        self.assertFalse(self.a.forecast_history("IND", "real_gdp_growth", 2026)["revisions"])
        self.assertRaises(ValueError, self.a.outlook, "USA", "real_gdp_growth", edition="invented")

    def test_annual_coverage_and_safe_ranking(self):
        c = self.a.compare("cpi_inflation", 2025)
        self.assertEqual(c.missing_countries, ("USA",))
        self.assertRaises(ValueError, c.highest)
        debt = self.a.compare("general_gov_gross_debt", 2024)
        self.assertEqual(len(debt.panels), 2)
        self.assertRaises(ValueError, debt.highest)
        self.assertTrue(
            self.a.compare("general_gov_gross_debt", 2024, countries=["JPN", "DEU"]).highest()
        )
        self.assertFalse(self.a.compare("real_gdp_growth", 2024, as_of="2025-01-01").sample_count)
        self.assertTrue(
            all(
                c.reading.record_class == "estimate"
                for c in self.a.compare("unemployment_ilo", 2024).panels[0].cells
            )
        )
        self.assertEqual(len(self.a.comparative_series("real_gdp_per_capita", 2023, 2025)), 3)
        self.assertIsNone(self.a.heatmap(2025)["wdi.USA.cpi_inflation"].statistic)

    def test_all_definitions_and_countries(self):
        for d in self.a.catalogue():
            s = self.a.series(d.country_iso3, d.series_id)
            self.assertEqual(s.definition.definition_id, d.definition_id)
            self.assertTrue(s.total, d.series_id)
        for c in {d.country_iso3 for d in self.a.catalogue()}:
            self.assertIn("wdi." + c + ".cpi_inflation", self.a.overview(c))

    @skipUnless(Path("data/coverage/india/selected.json").exists(), "India supplement required")
    def test_india_receipt_and_link(self):
        sid = IDS["cpi"]
        if sid not in {d.series_id for d in self.a.catalogue()}:
            self.skipTest("supplement not pinned to this snapshot")
        self.assertFalse(self.a.series("IND", sid, as_of="2026-12-26").rows)
        s = self.a.series("IND", sid, transformation="yoy")
        self.assertEqual(s.total, 155)
        self.assertEqual(s.rows[-1].value.quantize(Decimal(".01")), Decimal("6.17"))
        self.assertEqual(s.rows[-1].availability_basis, "local_first_seen")
        self.assertTrue(any("official_back_series" in r.quality_flags for r in s.rows))
        self.assertEqual(self.a.series("IND", IDS["gdp"]).rows[-1].period_label_native, "FY2026-27 Q2")

    @skipUnless(Path("data/coverage/us/evaluation.json").exists(), "US supplement required")
    def test_us_exact_vintage_and_base(self):
        a = self.a.vintage("GDPC1", "2022-03-31")
        b = self.a.vintage("GDPC1", "2026-10-29")
        self.assertEqual((a.definition.base_year, b.definition.base_year), ("2012", "2017"))
        self.assertEqual(b.rows[-1].value, Decimal("24611.077"))
        self.assertRaises(ValueError, self.a.vintage, "GDPC1", "2021-12-01")
