"""Offline research note built from attributed queries and checked against the local archive."""

from collections import Counter
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

from meridian.audit import COUNTRIES
from meridian.backfill.archive import atomic
from meridian.ingest.contracts import check, shift_month
from meridian.ingest.storage import inspect_run
from meridian.pit.india_extension import read_india
from meridian.warehouse.archive import reconcile_raw

from .features import base100, rolling, rolling_correlation
from .research import FISCAL, WDI, Research
from .supplements import IDS

REPORT = Path("reports/07_analytics_validation.md")


def _match(api, sid, r):
    """Verify archive checksums, response-to-ingest mapping and the selected service cell."""
    path = Path(api._paths[r.run_id])
    if path.parts[0] == "runs":
        path = Path(api._meta["input_root"]) / path
    manifest, registry, rows = inspect_run(path.parent)
    check(registry.series_id == sid and manifest.run_id == r.run_id)
    count = reconcile_raw(path.parent, manifest, registry, rows)
    check(count or registry.source in {"rbi", "mospi", "mospi-release"}, "missing retained response")
    matches = [
        x
        for x in rows
        if x.raw_payload_id == r.raw_payload_id
        and (x.period_start, x.period_end, x.period_label_native)
        == (r.period_start, r.period_end, r.period_label_native)
    ]
    check(len(matches) == 1 and matches[0].value_native == r.value_native, "native mismatch")
    value = Decimal(matches[0].value_native.replace(",", ""))
    check(value == r.value, "analytical value mismatch")
    return value


def _verify_growth(api, country, sid, target):
    """Recompute from original cells independently of the registered ratio implementation."""
    history = api.series(country, sid)
    anchor = date.fromisoformat(target)
    prior = shift_month(anchor, -12)
    pair = [x for x in history.rows if x.period_start in (prior, anchor)]
    check(len(pair) == 2)
    if country == "IND":
        kind = next(k for k, v in IDS.items() if v == sid)
        data = read_india(kind)
        values = []
        for r in pair:
            raw = next(x for x in data if x["period_start"] == str(r.period_start))
            check(raw["raw_payload_id"] == r.raw_payload_id)
            value = Decimal(raw["source_row"]["constant_price" if kind == "gdp" else "index"])
            check(value == r.value)
            values.append(value)
    else:
        values = [_match(api, sid, r) for r in pair]
    (row,) = api.series(country, sid, transformation="yoy", start=target, end=target).rows
    with localcontext() as ctx:
        ctx.prec = 48
        expected = (values[1] - values[0]) * 100 / values[0]
        check(
            abs(row.value - expected) <= Decimal("1e-18")
            and row.parent_ids == tuple(x.observation_id for x in pair),
            "growth reconciliation failed",
        )
    return pair, row


def _coverage(api):
    counts = Counter()
    stale = Counter()
    for d in api.catalogue():
        series = api._series(d.country_iso3, d.series_id)
        check(len({r.period_start for r in series.rows}) == series.total, "duplicate period")
        check(
            not any(
                r.record_class in {"projection", "forward_estimate", "staff_estimate"}
                for r in series.rows
            ),
            "external outlook leak",
        )
        key = "MoSPI supplement" if d.supplement_hash else "Warehouse"
        counts[key, "derived" if d.parent_series_id else "native"] += 1
        counts[key, "rows"] += series.total
        counts[key, "null"] += sum(r.value is None for r in series.rows)
        counts[key, "partial"] += sum(r.is_partial for r in series.rows)
        if series.context.freshness == "stale":
            stale[d.source.upper()] += 1
    breakdown = ", ".join(f"{name} {n}" for name, n in sorted(stale.items()))
    result = [
        "| Inventory | Native IDs | Derived IDs | Latest rows by period | Null | Partial |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key in ("Warehouse", "MoSPI supplement"):
        result.append(
            f"| {key} | "
            + " | ".join(
                f"{counts[key, a]:,}" for a in ("native", "derived", "rows", "null", "partial")
            )
            + " |"
        )
    result += [
        "",
        (
            f"{stale.total()} series exceed the review threshold using the last complete numeric period "
            f"({breakdown}). Partial months and newer estimates in the IMF outlook cannot reset this clock. "
            "The inventory retains WDI estimates and explicit nulls. It excludes IMF staff and forward "
            "estimates and projections. ALFRED exact supplemental panels are separate."
        ),
    ]
    return result


def _changes(api):
    overviews = {c: api.overview(c) for c in COUNTRIES}
    lines = [
        "## US and India readings",
        "",
        "| Source and series | Reference period | Level | Prior year | YoY | Availability |",
        "|---|---|---:|---:|---:|---|",
    ]
    for country, sid, target, title in (
        ("USA", "fred.USA.cpi_headline", "2026-11-01", "FRED / BLS CPIAUCNS, NSA index"),
        ("USA", "fred.USA.real_gdp", "2026-07-01", "FRED / BEA GDPC1, bn chained 2017 USD SAAR"),
        ("IND", IDS["cpi"], "2026-11-01", "MoSPI Combined CPI, 2024 = 100"),
        ("IND", IDS["gdp"], "2026-07-01", "MoSPI real GDP, 2022-23 INR crore"),
        ("IND", IDS["iip"], "2026-10-01", "MoSPI total IIP, 2022-23 = 100"),
    ):
        (prev, last), yoy = _verify_growth(api, country, sid, target)
        label = last.period_label_native
        if country == "USA":
            t = last.period_start
            label = f"{t.year} Q{(t.month - 1) // 3 + 1}" if ".real_gdp" in sid else f"{t:%b %Y}"
        lines.append(
            f"| {title} | {label} | {last.value:,.3f} | {prev.value:,.3f} | "
            f"{yoy.value:+.2f}% | {yoy.availability_basis} |"
        )
    lines += [
        "",
        (
            "Annual changes compare corresponding quarters or months. US GDP growth is a ratio of "
            "SAAR levels. India’s July–September quarter is fiscal Q2. The MoSPI archives are "
            "latest-revised, with an official CPI basket link at January 2025. "
            "Source levels were checked before display rounding."
        ),
        "",
    ]
    u = overviews["USA"]["fred.USA.unemployment"]
    c = next(c for c in u.changes if c.method == "mom")
    last = u.context.latest_valid
    lines.append(
        f"The US unemployment rate was {last.value:.1f}% in {last.period_start:%B %Y} "
        f"({c.value:+.1f} percentage points from {c.prior_period:%B %Y}, BLS UNRATE via FRED, monthly SA). "
        f"The sample SD of its {u.volatility.pairs} valid monthly changes over the last {u.window} "
        f"months was {u.volatility.change_sd:.2f} percentage points."
    )
    repo = overviews["IND"]["rbi.IND.repo_week_end"].context.latest_valid
    _match(api, "rbi.IND.repo_week_end", repo)
    lines += [
        "",
        (
            f"The RBI weekly extract records a {repo.value:.2f}% repo rate for the week ending "
            f"{repo.period_end} ({repo.source_release_id}). This is a sparse manual series."
        ),
    ]
    return lines


def _comparisons(api):
    lines = [
        "## International comparisons",
        "",
        "| Annual measure | Provider | 2024 | 2025 | Missing or outside historical scope in 2025 |",
        "|---|---|---:|---:|---|",
    ]
    for name in WDI + FISCAL:
        first, last = api.comparative_series(name, 2024, 2025)
        lines.append(
            f"| {name} | {last.source.upper()} | {first.sample_count}/10 | "
            f"{last.sample_count}/10 | {', '.join(last.missing_countries) or 'None'} |"
        )
    lines += [
        "",
        (
            "WDI uses national year labels. Unemployment and population are flagged estimates. "
            "Only historical WEO fiscal values qualify. India’s April–March fiscal year has a separate "
            "panel. No cross-calendar rankings."
        ),
        "",
        "| WDI year label 2025 | Real GDP growth (%) | CPI inflation (%) | Trade (% GDP) |",
        "|---|---:|---:|---:|",
    ]
    maps = []
    for name in ("real_gdp_growth", "cpi_inflation", "trade_share"):
        table = api.compare(name, 2025)
        maps.append(
            {c.context.definition.country_iso3: c.reading for p in table.panels for c in p.cells}
        )
    _match(api, "wdi.DEU.cpi_inflation", maps[1]["DEU"])
    for c in COUNTRIES:
        lines.append(
            f"| {c} | " + " | ".join(f"{m[c].value:.2f}" if c in m else "—" for m in maps) + " |"
        )
    heat = api.heatmap(2025)
    n = sum(h.statistic is not None and h.statistic.z_score is not None for h in heat.values())
    fiscal = api.compare("general_gov_gross_debt", 2024, countries=[c for c in COUNTRIES if c != "IND"])
    top = fiscal.highest(1)[0]
    lines += [
        "",
        (
            f"In the {fiscal.sample_count}-economy January–December WEO panel for 2024, "
            f"{top.context.definition.country_iso3} had the highest general government gross debt ratio "
            f"({top.reading.value:.2f}% of GDP). India is outside that calendar group."
        ),
        "",
        (
            f"The annual WDI heatmap has {n}/{len(heat)} usable 2025 cells. Each cell standardizes "
            "one country’s indicator over 2016–2025 with at least eight valid years. "
            "Inflation rankings are withheld because national reporting months are unverified."
        ),
    ]
    return lines


def _vintages(api):
    lines = [
        "## Vintage and edition checks",
        "",
        "| ALFRED information day | US 2026 Q3 real GDP, bn chained 2017 USD SAAR |",
        "|---|---:|",
    ]
    levels = []
    sid = "alfred.USA.real_gdp"
    for t in ("2026-10-28", "2026-10-29", "2026-11-30", "2026-12-26"):
        s = api.series("USA", sid, as_of=t, start="2026-07-01", end="2026-07-01")
        value = _match(api, sid, s.rows[0]) if s.rows else None
        levels.append(value)
        lines.append(f"| {t} | {value if value is not None else 'Unavailable'} |")
    check(levels[0] is None and all(x is not None for x in levels[1:]) and levels[1] != levels[2])
    panel = api.vintage("GDPC1", "2026-10-29")
    check(panel.rows[-1].value == levels[1])
    growth = api.vintage("GDPC1", "2026-10-29", transformation="yoy")
    older = api.vintage("GDPC1", "2022-03-31")
    lines += [
        "",
        (
            f"The separately verified October 29 panel gives {growth.rows[-1].value:.2f}% YoY. "
            "The isolated canonical release-day print has no same-cut denominator. "
            f"The March 2022 panel uses chained {older.definition.base_year} dollars."
        ),
        "",
    ]
    out = api.outlook("USA", "real_gdp_growth", start_year=2027, end_year=2027)
    (projection,) = out.rows
    check(projection.record_class == "projection")
    _match(api, out.definition.series_id, projection)
    counts = Counter(
        r.record_class for sid, rows in api._raw.items() if sid.startswith("imf.") for _, r in rows
    )
    history = api.forecast_history("USA", "real_gdp_growth", 2027)
    if len(history["editions"]) == 1:
        evidence = (
            "One edition is available for this target. Forecast revisions require a second edition."
        )
    else:
        evidence = (
            f"Across {len(history['editions'])} editions, "
            f"{len(history['revisions'])} forecast revisions can be measured."
        )
    lines += [
        (
            f"IMF WEO edition `{out.edition}` projects {projection.value:.2f}% annual US real GDP "
            f"growth for 2027. The archive has {counts['published']:,} historical rows, "
            f"{counts['staff_estimate']} staff estimates, {counts['projection']} confirmed IMF projections "
            f"and {counts['forward_estimate']} forward estimates with an unresolved projection boundary. "
            f"{evidence} No quarterly matching."
        )
    ]
    return lines


def _statistics(api):
    cpi = api.series("USA", "fred.USA.cpi_headline", transformation="yoy")
    jobs = api.series("USA", "fred.USA.nonfarm_payrolls", transformation="yoy")
    stat = rolling(cpi, window=60, minimum=48).rows[-1]
    r = rolling_correlation(jobs, cpi, window=60, minimum=48, lag=1).rows[-1]
    path = base100(
        api.series("USA", "fred.USA.cpi_headline"),
        api.series("USA", "fred.USA.cpi_food"),
        start="2020-01-01",
    )
    t, (headline, food) = path.rows[-1]
    return [
        "## Descriptive checks",
        "",
        (
            f"US monthly NSA CPI YoY, {stat.window_start:%b %Y} through {stat.period:%b %Y} "
            f"({stat.n}/60 valid, minimum 48), averaged {stat.mean:.2f}% with sample SD "
            f"{stat.sample_sd:.2f} percentage points. The final reading had a "
            f"percentile rank of {stat.percentile:.1f}."
        ),
        "",
        (
            f"The trailing Pearson correlation of US SA payroll YoY one month earlier with NSA CPI "
            f"YoY was {r.coefficient:.3f} over {r.n} exact pairs in that window. Both use FRED / BLS "
            "latest revisions. This measures association only."
        ),
        "",
        (
            f"Using January 2020 = 100, BLS headline and food CPI via FRED reached {headline:.2f} "
            f"and {food:.2f} in {t:%B %Y}. These are relative index paths, without contribution weights."
        ),
    ]


def validate():
    api = Research(verify_archive=True, archive=True)
    lines = [
        "# 07 · Analytics validation",
        "",
        (
            f"Verified snapshot `{api.snapshot_id}` reviewed {api.review_day}. "
            "All results use the local archive. No provider requests were made."
        ),
        "",
    ]
    for section in (_coverage, _changes, _comparisons, _vintages, _statistics):
        lines.extend(section(api))
        lines.append("")
    lines += [
        "## Reproduction and evidence",
        "",
        (
            "Run `python -m meridian.analytics validate` from the repository root. The command checks "
            "the input fingerprints, Parquet schemas, DuckDB checks and snapshot-bound supplements "
            "before replacing this report. Display precision does not affect source values."
        ),
        "",
        (
            "Reconciliation matched both US level pairs, the available ALFRED prints, German WDI inflation "
            "and a WEO projection against retained response bodies and parsed runs. The RBI check used the "
            "checksum-verified parsed extract. India’s six level cells matched the selected MoSPI source "
            "fields and receipt hashes. All five YoY calculations matched an independent difference-over-"
            "prior calculation within 1e-18 percentage points."
        ),
        "",
        (
            "[Methods](../docs/ANALYTICS_METHODS.md) · [Quality](04_data_quality.md) · "
            "[Cutoff evidence](05_model_readiness.md) · [Supplement](07_data_coverage_decision.md)"
        ),
        "",
    ]
    atomic(REPORT, "\n".join(lines).encode("utf8"))
    return REPORT
