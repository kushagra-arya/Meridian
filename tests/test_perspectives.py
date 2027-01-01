"""Controlled fixtures for accounting identities. Product values come only from verified series."""

from datetime import date
from unittest import TestCase

from meridian.ingest.contracts import shift_month
from meridian.service.perspectives import (
    Assumptions,
    budget_path,
    debt_path,
    industry_panel,
    per_person_panel,
)


class PerspectiveTests(TestCase):
    def test_anniversary_and_missing_month(self):
        d = date(2020, 1, 1)
        prices = {shift_month(d, i): 100 for i in range(13)}
        del prices[shift_month(d, 5)]
        prices[shift_month(d, 12)] = 120
        result = budget_path(prices, Assumptions(years=1, pay_raise=10, spending=100))
        self.assertEqual(result.observed_months, 12)
        self.assertIsNone(result.months[5].second)
        self.assertEqual(result.months[-2].first, 100)
        self.assertAlmostEqual(result.months[-1].first, 110)
        self.assertAlmostEqual(result.months[-1].second, 120)
        self.assertAlmostEqual(result.break_even_raise, 20)
        self.assertEqual(result.shortfalls, 1)
        self.assertIsNone(budget_path(prices, Assumptions(years=3)))

    def test_average_industrial_levels_before_computing_growth(self):
        d = date(2020, 4, 1)
        production = {shift_month(d, i): v for i, v in enumerate([50, 100, 150])}
        production.update({shift_month(d, 12 + i): 110 for i in range(3)})
        q = shift_month(d, 12)
        self.assertAlmostEqual(industry_panel({q: 4}, production)[0].second, 10)
        del production[shift_month(d, 13)]
        self.assertIsNone(industry_panel({q: 4}, production)[0].second)
        del production[shift_month(d, 14)]
        self.assertFalse(industry_panel({q: 4}, production))

    def test_person_changes_need_adjacent_years(self):
        labels = [date(i, 1, 1) for i in range(2020, 2024)]
        a, b, c, d = labels
        panel = per_person_panel({b: 3, c: 2, d: 1}, {a: 100, c: 200, d: 190})
        self.assertIsNone(panel[1].second)
        self.assertAlmostEqual(panel[-1].second, -5)

    def test_debt_signs_and_stabilising_balance(self):
        d = date(2022, 4, 1)
        first = debt_path(
            d, 80, -3, Assumptions(nominal_growth=0, balance_shift=1), "test", "stale"
        )
        self.assertEqual(first.years[-1].period, date(2027, 4, 1))
        self.assertEqual((first.years[-1].first, first.years[-1].second), (95, 90))
        a = Assumptions(nominal_growth=5, balance_shift=0)
        stable = debt_path(d, 105, -5, a, "test", "stale")
        self.assertAlmostEqual(stable.stabilising_balance, -5)
        self.assertTrue(all(x.first == x.second == 105 for x in stable.years))

    def test_assumption_boundaries(self):
        for field, value in (
            ("spending", 101),
            ("years", 2),
            ("nominal_growth", -100),
            ("pay_raise", float("nan")),
            ("balance_shift", -8),
        ):
            self.assertRaises(ValueError, Assumptions, **{field: value})
