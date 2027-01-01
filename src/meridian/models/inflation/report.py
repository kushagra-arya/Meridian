"""Attribution, machine-readable release ledger and a local content-addressed history."""

import csv
import io
from pathlib import Path

from meridian.backfill.archive import atomic, read, save, writer
from meridian.ingest.contracts import check, identity

from .study import Panel

ROOT = Path("data/models/inflation")
REPORT = Path("reports/11_inflation_decomposition.md")


def publish(panels):
    payload = {p.country: p.model_dump(mode="json") for p in panels}
    key = identity(payload)
    path = ROOT / (key + ".json")
    with writer(ROOT):
        if not path.exists():
            save(path, payload)
        saved = read(path)
        check(
            identity(saved) == key and all(Panel.model_validate(saved[p.country]) == p for p in panels),
            "invalid CPI history",
        )
    return path


def write_csv(panels):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(
        [
            "country",
            "period",
            "basket",
            "scope",
            "base",
            "adjustment",
            "status",
            "category_code",
            "label",
            "index",
            "yoy_pct",
            "mom_pct",
            "published_yoy",
            "yoy_change_pp",
            "mom_change_pp",
            "base_effect_pp",
            "current_move_pp",
            "same_sign_months_cap12",
            "weight_percent",
            "weight_kind",
            "valid_from",
            "valid_to",
            "vintage",
            "effect_pp",
            "effect_change_pp",
            "headline_yoy",
            "total_pp",
            "residual_pp",
            "threshold_pp",
            "coverage_percent",
            "complete_categories",
            "source",
            "statement",
            "snapshot",
        ]
    )
    for p in panels:
        for m in p.history:
            b = m.basket
            r = m.reconciliation
            for c in (m.headline, *m.components):
                weight = c.weight
                w.writerow(
                    [
                        p.country,
                        m.period,
                        b.definition,
                        b.scope,
                        b.base,
                        b.adjustment,
                        m.status,
                        c.code,
                        c.name,
                        c.level,
                        c.yoy,
                        c.mom,
                        c.published_yoy,
                        c.yoy_change_pp,
                        c.mom_change_pp,
                        c.base_effect_pp,
                        c.current_move_pp,
                        c.same_sign_yoy_months_12,
                        weight.percent if weight else None,
                        weight.kind if weight else None,
                        weight.valid_from if weight else None,
                        weight.valid_to if weight else None,
                        m.weight_vintage,
                        c.contribution_pp,
                        c.contribution_change_pp,
                        m.headline.yoy,
                        r.total_pp,
                        r.residual_pp,
                        r.threshold_pp,
                        r.coverage_percent,
                        r.complete,
                        c.source,
                        m.release_url,
                        p.snapshot_id,
                    ]
                )
    atomic(Path("reports/11_cpi_history.csv"), buf.getvalue().encode("utf8"))


def fmt(x):
    return "—" if x is None else f"{x:+.3f}"


def note(us, india, path):
    reviewed = [m for m in us.history if m.release_url]
    valid = [m for m in reviewed if m.period in us.supported_yoy]
    rejected = [m for m in reviewed if m.period not in us.supported_yoy]
    largest = max((abs(m.reconciliation.residual_pp) for m in valid), default=0)
    lines = [
        f"""# 11 · Inflation decomposition

**US CPI-U has {len(valid)} reconciled 12-month releases. India has descriptive component rates only. Neither basket supports monthly attribution here.** This study supplements the [earlier readiness decision](07_data_coverage_decision.md) with dated official observations. It does not promote the historical warehouse to a complete weight archive.

## US city average, all urban consumers

The [BLS method](https://www.bls.gov/cpi/factsheets/contributions-effects.htm) distinguishes percentage-point effects from shares of headline inflation. We use the unadjusted 12-month effects printed in Table 7. They already incorporate the provider’s treatment of weight changes. Table 1 supplies the unadjusted component indices on the 1982–84 base. Table 6 monthly effects are seasonally adjusted and excluded.

[All items](https://www.bls.gov/cpi/additional-resources/index-publication-level.htm) (SA0) splits into food (SAF1), energy (SA0E) and the official all-items-less-food-and-energy index (SA0L1E). No child rows enter the sum. Core is an official BLS aggregate. MERIDIAN constructs no custom core index.

### Supported 12-month accounting periods

Each linked release is one complete period. Headline is recalculated from FRED / BLS CPIAUCNS levels. The next column is the rounded BLS rate. Effects, their sum and the signed residual are in percentage points. Importance totals are percentages for the preceding month. Unrounded shares are unavailable.

| Month | Headline % | BLS % | Food | Energy | Core | Sum | Residual | Importance % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|"""
    ]
    for m in valid:
        r = m.reconciliation
        a, b, c = (r.effects_pp[k] for k in ("SAF1", "SA0E", "SA0L1E"))
        lines.append(
            f"| [{m.period:%Y-%m}]({m.release_url}) | {m.headline.yoy:.4f} | {m.headline.published_yoy} | "
            f"{a:+.3f} | {b:+.3f} | {c:+.3f} | {r.total_pp:.3f} | {r.residual_pp:+.6f} | {r.coverage_percent} |"
        )
    for m in rejected:
        lines.append(
            f"\n**Excluded {m.period:%Y-%m}** · {m.status}, residual {m.reconciliation.residual_pp} pp."
        )
    lines.append(f"""
Across reconciled releases the largest absolute discrepancy is {largest:.6f} pp. Three effects rounded to 0.001 pp allow about 0.0015 pp of combined rounding. The {us.threshold_pp} pp review limit also allows small index rounding. Raw weights and residuals are never renormalized. A larger discrepancy disables reconciled status and contributor ranking.

October 2025 is missing from all three warehouse series. This also prevents computing October 2026 YoY. Earlier months without verified effect tables retain descriptive rates only. The [calculation handbook](https://www.bls.gov/opub/hom/cpi/calculation.htm) explains the aggregation weights. A single month’s relative importance cannot reconstruct a year spanning a pivot.

### Component detail

| Latest reviewed release | YoY % | MoM % | Effect pp | Same-sign YoY run, capped at 12 |
|---|---:|---:|---:|---:|""")
    last = reviewed[-1]
    for x in last.components:
        lines.append(
            f"| {x.name} | {x.yoy:.3f} | {x.mom:.3f} | {fmt(x.contribution_pp) if last in valid else '—'} | {x.same_sign_yoy_months_12} |"
        )
    first = reviewed[0]
    names = {x.code: x.name for x in first.components}
    neg = first.reconciliation.negative
    sept = next(m for m in reviewed if m.period.month == 9)
    h = sept.headline
    if last.reconciliation.positive:
        lines.append(
            f"\nIn {last.period:%B %Y}, {names[last.reconciliation.positive[0]]} recorded the largest positive effect."
        )
    if neg:
        lines.append(
            f"In {first.period:%B}, {names[neg[0]]} contributed {first.reconciliation.effects_pp[neg[0]]:+.3f} pp."
        )
    lines.append(f"""

From August to September 2026 the headline rate changed {h.yoy_change_pp:+.3f} pp. The numerator movement accounted for {h.current_move_pp:+.3f} pp holding September’s comparison base fixed. Moving from the August to September year-earlier denominator accounted for {h.base_effect_pp:+.3f} pp holding the August current level fixed. These are arithmetic changes. November has no adjacent YoY comparison because October is missing.

| US series | Numeric levels | Valid YoY | Valid MoM |
|---|---:|---:|---:|""")
    for code in ("SA0", "SAF1", "SA0E"):
        values = [x for m in us.history for x in (m.headline, *m.components) if x.code == code]
        lines.append(
            f"| {code} | {sum(x.level is not None for x in values)} | {sum(x.yoy is not None for x in values)} | {sum(x.mom is not None for x in values)} |"
        )
    lines.append("""
## India · All India Combined

**contributions_unavailable** for every period. [MoSPI’s CPI 2024 FAQ](https://mospi.gov.in/uploads/documents/documents/1770891066052-Annexure_V.pdf) describes Jevons elementary aggregation and Young/modified Laspeyres higher-level aggregation. The two provisional Annex I statements give Combined indices and directly published inflation for all 12 divisions. They lack matched prior-year division levels and verified full-interval coefficients in this archive. No prior level was inferred from a rounded rate.

| Provisional release | Headline index | Published YoY % | Warehouse divisions | Warehouse weight % | Reviewed table % |
|---|---:|---:|---:|---:|---:|""")
    for m in india.history:
        lines.append(
            f"| [{m.period:%Y-%m}]({m.release_url}) | {m.headline.level:.2f} | {m.headline.yoy} | "
            f"3/12 | {m.warehouse_weight_percent} | {m.reconciliation.coverage_percent} |"
        )
    jan, nov = india.history
    lines.append("""
The January weight reference is FAQ 39 on page 21 of the January release. November uses the rounded division weights on page 6. The supplemental totals extend the three warehouse divisions only for those specific months. A complete reference table does not establish contribution eligibility.

| Division | January YoY % | November YoY % | Difference pp, ten months apart |
|---|---:|---:|---:|""")
    for a, b in zip(jan.components, nov.components, strict=True):
        check(a.code == b.code)
        lines.append(f"| {a.code} · {a.name} | {a.yoy} | {b.yoy} | {b.yoy - a.yoy:+.2f} |")
    current = india.standalone["mospi.IND.cpi_headline_2024_linked"]
    food = india.standalone["mospi.IND.cpi_legacy_cfpi"]
    revised = next(x.rate for x in current if x.period == jan.period)
    lines.append(f"""
**Vintage check.** January’s provisional headline {jan.headline.level:.2f} ({jan.headline.yoy}%) differs from the later [MoSPI series](https://api.mospi.gov.in/api/cpi/getCPIData) at {revised.level:.2f} ({revised.published_yoy}%). The two vintages remain separate. November’s revised-history calculation is {current[-1].rate.yoy:.4f}% versus the provisional published {nov.headline.yoy}%.

The standalone current headline starts January 2025. The [2012-base CFPI](https://api.mospi.gov.in/api/cpi/getCPIIndex) has {len(food)} monthly levels and {sum(x.rate.yoy is not None for x in food)} YoY rates. Its dates do not overlap the archived 2012-base general series. CFPI is separate from division 01. No rural/urban mixing, non-food residual index or custom core is produced.

## Checks and reproduction

US Table 1 current, previous-month and year-earlier levels match the national warehouse headline, food and energy rows for all {len(valid)} releases. For India, eight statement levels and six warehouse weights match the [original receipts](audit_evidence.json) and their archived release identities. Supplemental table observations are bounded public-source transcriptions. This is a retrospective study.

Run `python -m meridian.models.inflation` from the repository root. [Methods](../docs/INFLATION_DECOMPOSITION.md) · [Component ledger](11_cpi_history.csv) · [Source cells](../config/cpi_release_cells.csv)

- Snapshot `{us.snapshot_id}`, reviewed {us.snapshot_day}
- Version `{us.version}`, evidence `{us.evidence_hash}`
- Typed results including standalone histories `{path.as_posix()}`
""")
    return "\n".join(lines)


def generate(engine):
    panels = [engine.history(c) for c in ("USA", "IND")]
    path = publish(panels)
    text = note(*panels, path)
    write_csv(panels)
    atomic(REPORT, text.encode("utf8"))
    return {
        "report": str(REPORT),
        "bundle": str(path),
        "supported_yoy": {p.country: p.supported_yoy for p in panels},
        "supported_mom": [],
    }
