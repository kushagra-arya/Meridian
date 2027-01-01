"""Synthetic fixed arithmetic identities plus separate official release and archive checks."""

from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest import TestCase, skipUnless

from meridian.ingest.contracts import shift_month
from meridian.models.inflation import Inflation, Panel
from meridian.models.inflation.accounting import (
    UNAVAILABLE,
    Basket,
    Item,
    Weight,
    reconcile,
    validate_selection,
)
from meridian.models.inflation.study import rates


class ControlledCPI(TestCase):
    def setUp(self):
        self.basket = Basket(
            country="fixture",
            scope="national",
            definition="synthetic",
            base="2020",
            adjustment="NSA",
            formula="fixed_arithmetic",
        )
        self.period = date(2024, 1, 1)
        self.parents = {"root": None, "a": "root", "b": "root", "child": "a"}
        self.items = []
        for code, percent, value in [("a", 60, 110), ("b", 40, 95)]:
            weight = Weight(
                basket=self.basket,
                code=code,
                percent=percent,
                kind="fixed",
                vintage="test",
                valid_from=date(2023, 1, 1),
                valid_to=date(2024, 1, 31),
                source="synthetic",
            )
            self.items.append(
                Item(basket=self.basket, code=code, current=value, previous=100, weight=weight)
            )

    def calc(self, items=None, headline=104, prior=100, version="test"):
        return reconcile(
            self.basket,
            self.parents,
            ("a", "b"),
            self.items if items is None else items,
            self.period,
            12,
            D(headline),
            D(prior),
            D("0.002"),
            release="test",
            prior_version=version,
        )

    def test_identity_and_scaling(self):
        r = self.calc()
        self.assertEqual(self.items[0].weight.fraction, D("0.60"))
        self.assertEqual(r.effects_pp, {"a": 6, "b": -2})
        self.assertEqual((r.headline_rate, r.total_pp, r.residual_pp), (4, 4, 0))
        self.assertEqual((r.positive, r.negative), (("a",), ("b",)))
        self.assertEqual(r.status, "fixed_reconciled")

    def test_material_residual_remains_visible(self):
        r = self.calc(headline=105)
        self.assertEqual((r.total_pp, r.residual_pp), (4, 1))
        self.assertEqual(r.status, "material_residual")
        self.assertFalse(r.positive)
        self.assertEqual(self.calc(headline="104.001").status, "fixed_reconciled")

    def test_nonpositive_or_missing_inputs(self):
        self.assertEqual(self.calc(prior=0).status, UNAVAILABLE)
        for field in ({"current": None}, {"previous": D(0)}, {"weight": None}):
            r = self.calc([self.items[0].model_copy(update=field), self.items[1]])
            self.assertEqual(r.status, UNAVAILABLE)
            self.assertIsNone(r.residual_pp)
            self.assertFalse(r.effects_pp)

    def test_hierarchy_disjoint_and_acyclic(self):
        self.assertRaises(ValueError, validate_selection, self.parents, ["a", "child"])
        self.assertRaises(ValueError, validate_selection, self.parents, ["root", "b"])
        self.assertRaises(ValueError, validate_selection, self.parents, ["a", "a"])
        self.assertRaises(ValueError, validate_selection, {"a": "c", "c": "a"}, ["a"])
        validate_selection(self.parents, ["child", "b"])

    def test_coverage_and_wrong_country_or_base(self):
        r = self.calc(self.items[:1])
        self.assertEqual(r.status, UNAVAILABLE)
        self.assertEqual(r.coverage_percent, 60)
        self.assertFalse(r.complete)
        for key in ["country", "scope", "base", "adjustment", "definition"]:
            changed = self.basket.model_copy(update={key: "different"})
            other = self.items[0].model_copy(update={"basket": changed})
            self.assertRaises(ValueError, self.calc, [other, self.items[1]])
            w = self.items[0].weight.model_copy(update={"basket": changed})
            self.assertRaises(
                ValueError, self.calc, [self.items[0].model_copy(update={"weight": w}), self.items[1]]
            )

    def test_unknown_or_changed_weights(self):
        for version in (None, "old"):
            self.assertEqual(self.calc(version=version).status, UNAVAILABLE)
        for fields in [
            {"valid_from": None},
            {"valid_to": None},
            {"valid_from": self.period},
            {"valid_to": self.period},
            {"vintage": "other"},
            {"kind": "relative_importance"},
        ]:
            a, b = self.items
            w = a.weight.model_copy(update=fields)
            self.assertEqual(self.calc([a.model_copy(update={"weight": w}), b]).status, UNAVAILABLE)

    def test_base_effect_is_an_identity_not_a_filled_gap(self):
        t = self.period
        levels = {shift_month(t, -i): D(150 - i) for i in range(30)}
        r = rates(levels, t)
        self.assertAlmostEqual(
            r["current_move_pp"] + r["base_effect_pp"], r["yoy_change_pp"], places=13
        )
        self.assertLess(r["base_effect_pp"], 0)
        self.assertEqual(r["same_sign_yoy_months_12"], 12)
        del levels[shift_month(t, -13)]
        self.assertIsNone(rates(levels, t).get("base_effect_pp"))
        self.assertEqual(rates(levels, t)["same_sign_yoy_months_12"], 1)


@skipUnless(
    Path("data/warehouse/CURRENT.json").exists() and Path("data/coverage/india/selected.json").exists(),
    "private warehouse and Indian supplement required",
)
class VerifiedCPI(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Inflation()
        cls.us = cls.engine.history("USA")
        cls.ind = cls.engine.history("IND")

    def test_supported_months_and_published_effects(self):
        self.assertEqual(self.us.supported_yoy, tuple(date(2026, m, 1) for m in (*range(1, 10), 11)))
        self.assertEqual(self.us.supported_mom, ())
        for t in self.us.supported_yoy:
            m = self.engine.month("USA", t)
            r = m.reconciliation
            self.assertTrue(r.complete)
            self.assertLessEqual(abs(r.residual_pp), D("0.002"))
            self.assertLessEqual(abs(m.headline.yoy_difference_pp), D("0.05"))
            for c in m.components:
                self.assertEqual(c.weight.valid_from, shift_month(t, -1))
                self.assertEqual(c.weight.kind, "relative_importance")
        jan = self.engine.month("USA", "2026-01-01")
        self.assertEqual(jan.reconciliation.effects_pp["SA0E"], D("-0.010"))
        self.assertEqual(jan.reconciliation.negative, ("SA0E",))
        nov = self.us.history[-1]
        self.assertEqual(nov.reconciliation.total_pp, D("3.677"))
        self.assertEqual(nov.reconciliation.coverage_percent, D("100.001"))
        self.assertEqual(nov.reconciliation.positive[0], "SA0L1E")
        self.assertNotEqual(nov.reconciliation.residual_pp, 0)

    def test_no_backcasting_or_gap_bridging(self):
        old = self.engine.month("USA", "2024-11-01")
        self.assertEqual(old.status, UNAVAILABLE)
        self.assertTrue(all(c.weight is None and c.contribution_pp is None for c in old.components))
        oct26 = self.engine.month("USA", "2026-10-01")
        self.assertIsNone(oct26.headline.yoy)
        self.assertIsNotNone(oct26.headline.mom)
        self.assertEqual(oct26.status, UNAVAILABLE)
        nov = self.us.history[-1]
        self.assertIsNone(nov.headline.yoy_change_pp)
        self.assertIsNone(nov.components[0].contribution_change_pp)
        self.assertEqual(
            self.engine.month("USA", "2026-09-01").components[0].contribution_change_pp, D("-0.026")
        )

    def test_indian_reference_weights_and_versions(self):
        jan, nov = self.ind.history
        self.assertFalse(self.ind.supported_yoy)
        for m, pct in [(jan, "63.214"), (nov, "63.21")]:
            self.assertEqual(m.status, UNAVAILABLE)
            self.assertEqual(m.warehouse_weight_percent, D(pct))
            self.assertEqual(len(m.components), 12)
            self.assertEqual(sum(bool(r.weight.weight_id) for r in m.components), 3)
            self.assertTrue(
                all(
                    r.yoy is not None
                    and r.mom is None
                    and r.contribution_pp is None
                    and r.weight.valid_from == m.period
                    for r in m.components
                )
            )
            self.assertIsNone(m.reconciliation.residual_pp)
        self.assertEqual(jan.headline.level, D("104.46"))
        self.assertEqual(nov.headline.yoy, D("6.17"))
        self.assertEqual(nov.components[0].yoy, D("8.64"))
        current = self.ind.standalone["mospi.IND.cpi_headline_2024_linked"]
        self.assertEqual(current[12].rate.level, D("104.45"))
        self.assertIsNone(current[11].rate.yoy)
        legacy = self.ind.standalone["mospi.IND.cpi_legacy_cfpi"]
        self.assertEqual(sum(x.rate.yoy is not None for x in legacy), 132)
        self.assertTrue(all(x.rate.weight is None for x in legacy))

    def test_serialization_and_unreviewed_country(self):
        for panel in (self.ind, self.us):
            self.assertEqual(Panel.model_validate_json(panel.model_dump_json()), panel)
        self.assertRaises(ValueError, self.engine.history, "GBR")
        self.assertRaises(ValueError, self.engine.month, "IND", "2026-02-01")
