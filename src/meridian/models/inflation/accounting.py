"""CPI accounting. A provider effect and a fixed-weight index identity are distinct contracts."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from meridian.ingest.contracts import check, shift_month
from meridian.warehouse.derive import ratio

D = Decimal
UNAVAILABLE = "contributions_unavailable"


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Basket(Record):
    country: str
    scope: str
    definition: str
    base: str
    adjustment: str
    formula: Literal["bls_effects", "fixed_arithmetic", "descriptive"]


class Weight(Record):
    basket: Basket
    code: str
    percent: D = Field(gt=0, le=100)
    kind: Literal["fixed", "relative_importance", "reference_only"]
    vintage: str
    valid_from: date | None
    valid_to: date | None
    source: str
    weight_id: str | None = None

    @property
    def fraction(self):
        return self.percent / 100

    def covers(self, start, end):
        return bool(
            self.vintage
            and self.valid_from
            and self.valid_to
            and self.valid_from <= start <= end <= self.valid_to
        )


class Item(Record):
    basket: Basket
    code: str
    current: D | None
    previous: D | None
    weight: Weight | None
    effect: D | None = None
    release: str | None = None
    effect_period: date | None = None


class Reconciliation(Record):
    status: Literal[
        "contributions_unavailable",
        "material_residual",
        "official_effects_reconciled",
        "fixed_reconciled",
    ]
    headline_rate: D | None
    effects_pp: dict[str, D]
    total_pp: D | None
    residual_pp: D | None
    threshold_pp: D
    category_count: int
    expected_count: int
    coverage_percent: D | None
    complete: bool
    positive: tuple[str, ...] = ()
    negative: tuple[str, ...] = ()
    flags: tuple[str, ...]


def validate_selection(parents, codes):
    check(len(codes) == len(set(codes)), "duplicate component")
    for code in codes:
        check(code in parents, "unknown category")
        visited = {code}
        node = parents[code]
        while node is not None:
            check(node in parents and node not in visited, "invalid CPI hierarchy")
            check(node not in codes, "parent and child overlap")
            visited.add(node)
            node = parents[node]


def reconcile(
    basket,
    parents,
    expected,
    items,
    period,
    lag,
    headline,
    prior,
    threshold,
    *,
    release=None,
    prior_version=None,
    official=None,
):
    """Compute only with complete disjoint inputs. A missing residual is never a zero residual."""
    check(period.day == 1 and lag in (1, 12) and threshold >= 0)
    validate_selection(parents, expected)
    validate_selection(parents, [i.code for i in items])
    check(expected and all(i.code in expected for i in items), "unexpected category")
    start = shift_month(period, -lag)
    end = shift_month(period, 1) - timedelta(days=1)
    previous_month = shift_month(period, -1)
    rate = ratio(headline, prior)
    weighted = [i for i in items if i.weight is not None]
    for i in items:
        check(i.basket == basket, "incompatible geography, base or CPI definition")
        if i.weight:
            check(i.weight.basket == basket and i.weight.code == i.code, "incompatible weight")
    total = sum((i.weight.percent for i in weighted), D(0)) if weighted else None
    precision = sum((D(5).scaleb(i.weight.percent.as_tuple().exponent - 1) for i in weighted), D(0))
    tolerance = min(D("0.1"), precision)
    coverage_ok = total is not None and abs(total - 100) <= tolerance
    complete = len(weighted) == len(expected) and coverage_ok
    fields = {
        "headline_rate": rate,
        "category_count": len(items),
        "expected_count": len(expected),
        "coverage_percent": total,
        "complete": complete,
        "threshold_pp": threshold,
    }

    def blocked(reason):
        return Reconciliation(
            **fields,
            status=UNAVAILABLE,
            effects_pp={},
            total_pp=None,
            residual_pp=None,
            flags=(reason,),
        )

    if rate is None:
        return blocked("missing_or_nonpositive_headline_pair")
    if not complete:
        return blocked("missing_categories_or_incomplete_weights")
    if any(i.current is None or i.previous is None or min(i.current, i.previous) <= 0 for i in items):
        return blocked("missing_or_nonpositive_component_pair")
    if basket.formula == "fixed_arithmetic":
        if not prior_version or not release or prior_version != release:
            return blocked("unknown_or_changed_weights")
        if any(
            i.weight.kind != "fixed" or i.weight.vintage != release or not i.weight.covers(start, end)
            for i in items
        ):
            return blocked("weight_not_valid_for_entire_comparison")
        effects = {i.code: 100 * i.weight.fraction * (i.current - i.previous) / prior for i in items}
        status = "fixed_reconciled"
    elif basket.formula == "bls_effects":
        if basket.country != "USA" or basket.adjustment != "NSA" or lag != 12 or not release:
            return blocked("wrong_effect_basis")
        if any(
            i.effect is None
            or i.release != release
            or i.effect_period != period
            or i.weight.kind != "relative_importance"
            or i.weight.vintage != release
            or not i.weight.covers(previous_month, period - timedelta(days=1))
            for i in items
        ):
            return blocked("missing_or_mismatched_provider_effect")
        effects = {i.code: i.effect for i in items}
        status = "official_effects_reconciled"
    else:
        return blocked("no_supported_aggregation")
    summed = sum(effects.values(), D(0))
    residual = rate - summed
    material = abs(residual) > threshold
    flags = ["unexplained_residual"] if material else ["within_rounding_limit"]
    if official is not None and abs(rate - official) > D("0.05"):
        material = True
        flags.append("official_headline_disagrees")
    if total != 100:
        flags.append("rounded_weight_sum_no_rescaling")
    return Reconciliation(
        **fields,
        status="material_residual" if material else status,
        effects_pp=effects,
        total_pp=summed,
        residual_pp=residual,
        flags=tuple(flags),
        positive=()
        if material
        else tuple(k for k in sorted(effects, key=effects.get, reverse=True) if effects[k] > 0),
        negative=()
        if material
        else tuple(k for k in sorted(effects, key=effects.get) if effects[k] < 0),
    )
