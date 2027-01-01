"""The editorial sequence is fixed. Every reading comes from a single in-memory generation."""

from datetime import date
from functools import lru_cache

from meridian.ingest.contracts import shift_month

from .contracts import compare
from .perspectives import GDP, Assumptions, build_perspectives
from .prices import INDEX, power
from .print_layout import BLUE, CLAY, SUB, TEAL, WASH, Book, L, R, fmt, pct

NAMES = {"USA": "United States", "IND": "India", "both": "United States and India"}
INDUSTRY = {
    "USA": "fred.USA.industrial_production.yoy",
    "IND": "mospi.IND.iip_overall_2022_23.yoy",
}
RATE = {"USA": "fred.USA.effective_funds", "IND": "rbi.IND.repo_week_end"}
TARGET = {
    "usa_ip": "US industrial production growth",
    "usa_unemployment": "US unemployment rate",
    "ind_cpi": "India consumer price inflation",
    "usa_cpi": "US consumer price inflation",
}
STATES = {
    "inflationary_slowdown": "Inflationary slowdown",
    "inflationary_expansion": "Inflationary expansion",
    "disinflationary_expansion": "Disinflationary expansion",
    "disinflationary_slowdown": "Disinflationary slowdown",
    "near_threshold": "Near threshold",
}
COLORS = dict(zip(STATES, [CLAY, TEAL, BLUE, "#7751A4", "#778782"], strict=True))


def month(d):
    return d.strftime("%b %Y")


def quarter(d, c="USA"):
    if c == "IND":
        y = d.year - int(d.month < 4)
        return f"FY{y}/{(y + 1) % 100:02} Q{(d.month - 4) % 12 // 3 + 1}"
    return f"Q{(d.month - 1) // 3 + 1} {d.year}"


def band(pair):
    return f"{fmt(pair[0])} to {fmt(pair[1])}" if pair and None not in pair else "-"


def render(s, scope, simulation=None, perspectives=None):
    countries = ("USA", "IND") if scope == "both" else (scope,)
    book = Book(NAMES[scope])

    @lru_cache(maxsize=40)
    def readings(sid):
        series = s.db._series(sid.split(".")[1], sid, end=s.day)
        return {
            r.period_start: float(r.value) if r.usable else None for r in series.rows
        }

    def window(sid, n, step=1):
        points = readings(sid)
        if not points:
            return [], []
        end = max(points)
        dates = [shift_month(end, -step * j) for j in reversed(range(n))]
        dates = [d for d in dates if d >= min(points)]
        return dates, [points.get(d) for d in dates]

    cover = []
    summary = []
    for c in countries:
        ds, g = window(GDP[c], 2, 3)
        ms, p = window(INDEX[c] + ".yoy", 2)
        if not ds or not ms:
            raise ValueError("Missing headline series")
        cover.extend(
            [
                (c + " GDP growth", pct(g[-1]), quarter(ds[-1], c)),
                (c + " inflation", pct(p[-1]), month(ms[-1])),
            ]
        )
        if len(g) == 2 and None not in g:
            summary.append(
                f"{'US' if c == 'USA' else 'Indian'} growth moved from {pct(g[0])} to {pct(g[1])} in {quarter(ds[-1], c)}, measured against a year earlier."
            )
    book.cover(
        cover,
        " ".join(summary)
        + " See how output, household budgets and borrowing pressures changed.",
    )
    if len(countries) == 2:
        comparison(book, s, readings)
    for c in countries:
        economy(book, c, window, readings)
        inputs = (perspectives or {}).get(c, Assumptions())
        view = build_perspectives(s, c, inputs)
        comparisons_page(book, view)
        prices(book, s, c, window, readings)
        if c == "USA" and s.regimes:
            regimes(book, s.regimes)
        breaks(book, s, c, readings)
        if c == "USA":
            nowcast(book, s)
        forecasts(book, s, c, window)
        if c == "USA" and simulation:
            scenario(book, simulation, s.day)
        fiscal(book, c, readings)
        experiments_page(book, view)
        outlook(book, s, c)
        evaluation(book, s, c)
    sources(book, s, countries)
    return book.finish()


def comparison(b, s, get):
    b.page("Comparison   /   Annual indicators", "Two economies in context")
    b.para(
        129,
        "A country can grow quickly while its output per person remains much lower. Start with growth, then use the table to compare living standards, employment and trade under the same annual labels.",
    )
    metrics = [
        ("real_gdp_growth", "Real GDP growth", "%"),
        ("real_gdp_per_capita", "GDP per person", "2015 USD"),
        ("cpi_inflation", "Consumer inflation", "%"),
        ("unemployment_ilo", "Unemployment, ILO estimate", "%"),
        ("trade_share", "Exports plus imports", "% GDP"),
        ("current_account_share", "Current account", "% GDP"),
        ("population", "Population", "people"),
        ("life_expectancy_at_birth", "Life expectancy", "years"),
    ]
    panel = {
        k: [
            {d.year: v for d, v in get(f"wdi.{c}.{k}").items() if v is not None}
            for c in ("USA", "IND")
        ]
        for k, _, _ in metrics
    }
    years = set.union(*(set(x) for x in panel["real_gdp_growth"]))
    if not years:
        b.para(190, "No annual growth panel is available.")
        return
    dates = list(range(max(years) - 9, max(years) + 1))
    b.heading(199, "Real output growth", "Annual change")
    b.plot(
        227,
        186,
        list(map(str, dates)),
        [
            (n, [x.get(y) for y in dates], color)
            for x, n, color in zip(
                panel["real_gdp_growth"],
                ("United States", "India"),
                (TEAL, CLAY),
                strict=True,
            )
        ],
    )
    rows = []
    for key, title, unit in metrics:
        us, ind = panel[key]
        common = max(us.keys() & ind.keys(), default=None)
        rows.append(
            (
                title,
                common or "-",
                fmt(us.get(common), 0 if key == "population" else 2),
                fmt(ind.get(common), 0 if key == "population" else 2),
                unit,
            )
        )
    b.heading(451, "Latest shared year for each measure", "World Bank   /   WDI")
    b.table(
        467,
        ["Indicator", "Year", "United States", "India", "Unit"],
        rows,
        [L + 6, 262, 363, 470, R - 5],
    )
    b.para(
        707,
        "These are national reporting labels. Underlying fiscal months can differ. Output per person is in constant 2015 dollars and does not adjust for purchasing power. The two countries are not ranked.",
    )


def economy(b, c, window, get):
    us = c == "USA"
    b.page(NAMES[c] + "   /   Activity", "How fast is the economy growing?")
    dates, v = window(GDP[c], 20, 3)
    ms, p = window(INDEX[c] + ".yoy", 60)
    jobs = "fred.USA.unemployment" if us else INDUSTRY[c]
    md, m = window(jobs, 36)
    rates = [(d, x) for d, x in get(RATE[c]).items() if x is not None]
    end = dates[-1]
    qprices = [get(INDEX[c] + ".yoy").get(shift_month(d, 2)) for d in dates]
    b.para(
        128,
        f"In {quarter(end, c)}, real output growth was {pct(v[-1])} compared with a year earlier. The inflation reading for the quarter's final month was {pct(qprices[-1])}. The two rates can move in different directions.",
    )
    b.stats(
        176,
        [
            ("Real GDP", pct(v[-1]), quarter(end, c)),
            ("Inflation", pct(p[-1]), month(ms[-1])),
            (
                "Unemployment" if us else "Industry growth",
                pct(m[-1]) if m else "-",
                month(md[-1]) if md else "Unavailable",
            ),
            (
                "Fed funds" if us else "Repo rate",
                pct(rates[-1][1]) if rates else "-",
                month(rates[-1][0]) if rates else "Unavailable",
            ),
        ],
    )
    b.heading(299, "Growth and household prices", "Year over year")
    b.plot(
        323,
        166,
        [quarter(d, c) for d in dates],
        [("Real GDP", v, TEAL), ("Quarter-end inflation", qprices, CLAY)],
    )
    b.heading(
        524,
        "Who is looking for work?" if us else "What is happening in industry?",
        "Monthly",
    )
    b.plot(
        547,
        136,
        list(map(month, md)),
        [
            (
                "Unemployment rate" if us else "Industrial output growth vs a year ago",
                m,
                BLUE,
            )
        ],
    )
    b.para(
        711,
        (
            "Unemployment measures the share of the workforce without a job and seeking one. US GDP uses inflation-adjusted, annualised levels. The chart compares years, not annualised quarterly growth. BEA, BLS and Federal Reserve via FRED."
            if us
            else "Industrial production measures activity in industries such as mining and manufacturing. India uses April to March fiscal years and constant 2022-23 prices for GDP. Sources include MoSPI and the RBI week-end repo series. India lacks enough comparable quarters for a GDP nowcast."
        ),
    )


def prices(b, s, c, window, get):
    us = c == "USA"
    b.page(NAMES[c] + "   /   Household budgets", "What can the same money buy?")
    dates, headline = window(INDEX[c] + ".yoy", 60)
    d = dates[-1]
    unit = "USD" if us else "INR"
    wallet = power(s, c, d, 5)
    if wallet and wallet.basket_cost:
        b.para(
            129,
            f"A basket that cost {unit} 100 in {month(wallet.months[0].period)} cost {unit} {fmt(wallet.basket_cost)} in {month(d)}. With the same 100, a household could buy what {unit} {fmt(wallet.months[-1].buying_power)} bought five years earlier. This calculation holds income fixed.",
        )
        b.plot(
            195,
            124,
            [month(x.period) for x in wallet.months],
            [
                (
                    "Purchasing power of 100 in starting-month prices (" + unit + ")",
                    [x.buying_power for x in wallet.months],
                    TEAL,
                )
            ],
            unit="",
        )
    else:
        b.para(
            136,
            "A five-year comparison requires both endpoint index readings. No missing prices were filled.",
        )
    lines = [("Headline", headline, TEAL)]
    if us:
        for k, col in [("food", CLAY), ("energy", BLUE)]:
            lines.append(
                (
                    k.capitalize(),
                    [get("fred.USA.cpi_" + k + ".yoy").get(t) for t in dates],
                    col,
                )
            )
    else:
        food = next((x for x in s.inflation_history.get(c, []) if x.code == "01"), None)
        if food:
            values = {x.period: float(x.value) for x in food.points}
            lines.append((food.name, [values.get(t) for t in dates], CLAY))
    b.heading(
        350,
        "Prices compared with a year earlier",
        "BLS via FRED" if us else "MoSPI   /   Linked national CPI",
    )
    b.plot(375, 126, list(map(month, dates)), lines)
    if c not in s.cpi or not s.cpi[c].history:
        b.para(570, "No reviewed component release is available.")
        return
    row = s.cpi[c].history[-1]
    exact = (
        row.period in s.cpi[c].supported_yoy
        and row.status == "official_effects_reconciled"
    )
    b.heading(
        530,
        "Contributions to inflation" if exact else "Price changes by category",
        month(row.period),
    )
    pairs = [(x.name, x.contribution_pp if exact else x.yoy) for x in row.components]
    b.bars(
        553,
        [(name, float(v)) for name, v in pairs if v is not None],
        " pp" if exact else "%",
        28 if exact else 14.6,
    )
    if exact:
        b.para(
            660,
            f"Each bar shows how many percentage points a category added to inflation. Category size matters as well as its price change. The difference from headline inflation after adding these effects was {fmt(row.reconciliation.residual_pp, 6)} percentage points.",
        )
        b.para(
            740,
            f"Source · {row.weight_vintage}. Unadjusted annual effects. A gap means the same-month comparison is unavailable.",
            size=9,
            leading=12,
        )
    else:
        conflicts = [
            x.name
            for x in s.inflation_history.get(c, [])
            if any(r.period == row.period for r in x.conflicts)
        ]
        caveat = (
            " The release and API disagree for "
            + ", ".join(conflicts)
            + ". The bars use release values."
            if conflicts
            else ""
        )
        b.para(
            738,
            "These are annual price changes from the national release. Full-period weights are unverified, so no effects are assigned."
            + caveat,
            size=9,
            leading=12,
            limit=4,
        )


def regimes(b, d):
    b.page("United States   /   Economic patterns", "When did the pattern change?")
    cur = d.current
    state = cur.rule
    b.para(
        130,
        f"{quarter(cur.start)} was classified as {STATES.get(state, 'unclassified').lower()}. The change in smoothed growth was {fmt(cur.growth_change)} percentage points. The corresponding change in inflation was {fmt(cur.inflation_change)} points. These labels describe revised data in hindsight.",
    )
    b.heading(200, "A quarter at a time", "Growth and inflation momentum")
    pts = [p for p in d.history if p.rule]
    for i, p in enumerate(d.history):
        w = (R - L) / len(d.history)
        if p.rule:
            b.box(L + w * i, 218, w - 0.45, 23, COLORS[p.rule])
    b.text(L, 256, quarter(d.history[0].start), 9)
    b.text(R, 256, quarter(cur.start), 9, right=True)
    for i, (k, v) in enumerate(STATES.items()):
        x = L + i % 3 * 174
        y = 280 + i // 3 * 16
        b.dot(x + 3, y - 3, COLORS[k], 3)
        b.text(x + 12, y, v, 9)
    b.heading(342, "Where each quarter landed")
    x = L + 126
    y = 471
    b.box(L, 363, 252, 213, WASH)
    b.line(x, 363, x, 576)
    b.line(L, y, L + 252, y)
    mx = max(abs(p.growth_change) for p in pts) or 1
    my = max(abs(p.inflation_change) for p in pts) or 1
    for p in pts:
        b.dot(
            x + p.growth_change * 110 / mx,
            y - p.inflation_change * 86 / my,
            COLORS[p.rule],
            2.4,
        )
    b.text(L + 7, 376, "Faster inflation", 8, color=SUB)
    b.text(L + 245, 569, "Faster growth", 8, color=SUB, right=True)
    b.para(
        378,
        "Each dot is a quarter. Dots to the right show growth picking up. Dots higher up show inflation rising. Both measures compare two-quarter averages.",
        x=320,
        width=225,
        limit=6,
    )
    b.para(
        490,
        "The middle of each axis is zero. A slowdown can still mean output grew, just more slowly. These patterns are not official recession dates.",
        x=320,
        width=225,
        limit=6,
    )
    b.heading(617, "What followed this pattern?", "Historical counts")
    rows = [
        t for t in d.transitions if t.path == "rule" and t.previous == state and t.count
    ]
    b.bars(
        640,
        [(STATES[t.following], t.count) for t in sorted(rows, key=lambda t: -t.count)],
        "",
        20,
    )
    b.para(
        749,
        f"Observed outcomes across {sum(t.count for t in rows)} earlier transitions from this state. They are historical counts, not a forecast of the next quarter. Sources include BEA and BLS via FRED.",
        size=9,
        leading=12,
    )


def breaks(b, s, c, get):
    studies = [
        s.breaks[k]
        for k in (["usa_gdp", "usa_cpi"] if c == "USA" else ["ind_cpi"])
        if k in s.breaks
    ]
    if not studies:
        return
    b.page(
        NAMES[c] + "   /   Structural changes", "Temporary swings or lasting shifts?"
    )
    b.para(
        127,
        "A dashed marker indicates a possible change in the usual level or size of swings. The test uses later observations too. It cannot tell us what caused a change or when it first became obvious.",
    )
    for i, d in enumerate(studies):
        y = 189 + 297 * i
        gdp = d.target == "usa_gdp"
        values = get(d.provenance.sources[0].series_id)
        periods = [g.span for g in d.segments if g.used]
        if not periods:
            b.para(y + 30, "History too short for a reliable test.")
            continue
        start = min(p.first for p in periods)
        end = max(p.last for p in periods)
        dates = []
        while start <= end:
            dates.append(start)
            start = shift_month(start, 3 if gdp else 1)
        events = [e for g in d.segments if g.used for e in g.candidates if e.primary]
        b.heading(
            y, "Real GDP growth" if gdp else "Consumer inflation", "Year over year"
        )
        b.plot(
            y + 23,
            141 if len(studies) > 1 else 205,
            [(quarter if gdp else month)(t) for t in dates],
            [
                (
                    "Observed",
                    [
                        values.get(t)
                        if any(p.first <= t <= p.last for p in periods)
                        else None
                        for t in dates
                    ],
                    TEAL,
                )
            ],
            marks=[dates.index(e.period) for e in events if e.period in dates],
        )
        top = y + (170 if len(studies) > 1 else 245)
        rows = []
        for e in events:
            key = "mean_yoy" if e.channel == "mean" else "mean_absolute_step"
            rows.append(
                (
                    (quarter if gdp else month)(e.period),
                    "Average rate (%)" if e.channel == "mean" else "Typical swing (pp)",
                    fmt(getattr(e.before, key)),
                    fmt(getattr(e.after, key)),
                    e.sensitivity,
                )
            )
        if rows:
            b.table(
                top,
                ["Start", "Measure", "Before", "After", "Sensitivity"],
                rows[:4],
                [L + 5, 270, 342, 410, R - 6],
                19,
            )
        else:
            b.para(top + 12, "No primary change detected at this setting.")
        if len(rows) > 4:
            b.text(
                L,
                top + 107,
                "First four boundaries shown. See the dashboard for the remaining tests.",
                8,
            )
    if c == "IND":
        b.heading(554, "A change in measurement")
        b.para(
            581,
            "The CPI basket changed in January 2025. Meridian keeps the two sides separate when testing for shifts. A new basket changes what the index measures, so it could otherwise be mistaken for a change in household prices.",
        )
        b.heading(675, "Limits on GDP analysis")
        b.para(
            702,
            "The current GDP series is too short to support a reliable quarterly regime history or GDP nowcast. Monthly inflation can still be studied on its own.",
        )
    b.para(
        766,
        ("BEA and BLS via FRED" if c == "USA" else "MoSPI national CPI")
        + "   /   Retrospective PELT. A sensitive boundary depends more strongly on the penalty chosen.",
        size=8.8,
        leading=11,
    )


def nowcast(b, s):
    runs = [
        p.result
        for p in s.registry.predictions
        if p.kind == "retrospective_nowcast" and s.registry.models[p.model_id].active
    ]
    if not runs:
        return
    target = max(x.quarter for x in runs)
    runs = sorted((x for x in runs if x.quarter == target), key=lambda x: x.cutoff)
    last = runs[-1]
    b.page("United States   /   GDP nowcast", "Before the first GDP release")
    b.para(
        128,
        f"The model estimated {pct(last.point)} real growth for {quarter(target)} compared with a year earlier. These are experimental reconstructions of what could have been estimated using information available at each cutoff.",
    )

    def interval(r, n):
        return next(
            (
                (x.lower, x.upper)
                for x in r.intervals
                if x.nominal == n and x.lower is not None and x.upper is not None
            ),
            None,
        )

    b.heading(204, "The same quarter, revisited", "Year-over-year growth")
    b.plot(
        232,
        182,
        [r.cutoff.strftime("%d %b %Y") for r in runs],
        [
            ("Model estimate", [r.point for r in runs], TEAL),
            ("95% range", [None] * len(runs), "#85BAAC"),
        ],
        intervals=[interval(r, 95) for r in runs],
    )
    b.table(
        444,
        ["Cutoff", "Stage", "Estimate", "80% range", "95% range", "Payroll months"],
        [
            (
                r.cutoff,
                r.stage,
                pct(r.point),
                band(interval(r, 80)),
                band(interval(r, 95)),
                sum(r.features.payroll_mask),
            )
            for r in runs
        ],
        [L + 6, 157, 232, 339, 443, R - 6],
    )
    b.para(
        571,
        "Each estimate uses only payroll releases and GDP information then available. The ranges come from a small set of previous errors. A dash means the evidence was too thin for that interval.",
    )
    b.heading(664, "How to interpret the estimate")
    b.para(
        690,
        f"The target is the first official GDP release. Training for the last estimate ended in {quarter(last.training_end)} with {last.training_n} quarters. The {last.model_version} replay uses BEA and BLS releases from ALFRED.",
        limit=5,
    )

    changes = s.pit.revisions("alfred.USA.real_gdp")
    last_change = max(
        changes, key=lambda v: (v["known_by"], v["period_start"]), default=None
    )
    if last_change:
        d = date.fromisoformat(str(last_change["period_start"])[:10])
        before = fmt(last_change["before"]["value"], 3)
        after = fmt(last_change["after"]["value"], 3)
        b.para(
            748,
            f"Why dates matter   /   {quarter(d)} real GDP moved from {before} to {after} billion chained dollars at an annual rate across archived readings, visible by {last_change['known_by']}.",
            size=9,
            leading=12,
        )


def forecasts(b, s, c, window):
    monthly = [
        p.result
        for p in s.registry.predictions
        if p.kind == "monthly_issue"
        and p.result.country == c
        and s.registry.models[p.model_id].active
    ]
    targets = ["usa_ip", "usa_unemployment"] if c == "USA" else ["ind_cpi"]
    if c == "USA" and any(x.name == "usa_cpi" for x in monthly):
        targets.append("usa_cpi")
    for k in targets:
        group = [x for x in monthly if x.name == k]
        b.page(NAMES[c] + "   /   Monthly outlook", TARGET[k])
        if not group:
            b.para(142, "No current forecast was issued for this target.")
            continue
        cutoff = max(x.cutoff for x in group)
        rows = sorted((x for x in group if x.cutoff == cutoff), key=lambda x: x.target)
        first = rows[0]
        series_id = (
            first.series_id if k == "usa_unemployment" else first.series_id + ".yoy"
        )
        ds, v = window(series_id, 24)
        interval_level = 95 if any(x.range95 for x in rows) else 80
        cutoff_text = f"At the {cutoff} cutoff, the" if cutoff != s.day else "The"
        b.para(
            132,
            f"The last available observation is {pct(v[-1])} for {month(ds[-1])}. {cutoff_text} {first.horizon}-month model estimated {pct(first.point)} for {month(first.target)}. Look at the ranges alongside the central estimate.",
        )
        b.heading(
            205,
            "History and dated estimates",
            "% of the workforce" if k == "usa_unemployment" else "Year over year",
        )
        values = dict(zip(ds, v, strict=True))
        future = {r.target: r for r in rows}
        timeline = [ds[0]]
        while timeline[-1] < max(max(future), ds[-1]):
            timeline.append(shift_month(timeline[-1], 1))
        b.plot(
            235,
            185,
            list(map(month, timeline)),
            [
                ("Observed", [values.get(t) for t in timeline], TEAL),
                (
                    "Meridian estimate",
                    [future[t].point if t in future else None for t in timeline],
                    CLAY,
                ),
                (f"{interval_level}% range", [None] * len(timeline), "#85BAAC"),
            ],
            intervals=[
                getattr(future[t], f"range{interval_level}") if t in future else None
                for t in timeline
            ],
        )
        b.table(
            449,
            ["Target", "Lead", "Estimate", "80% range", "95% range", "Model"],
            [
                (
                    month(x.target),
                    f"{x.horizon}m",
                    pct(x.point),
                    band(x.range80),
                    band(x.range95),
                    x.champion.replace("_", " "),
                )
                for x in rows
            ],
            [L + 6, 152, 225, 336, 442, R - 6],
        )
        b.para(
            584,
            "The isolated dots are model estimates. A dash means too little evidence for that range. The ranges use earlier forecasting errors at each horizon and can be unreliable during sudden shifts.",
        )
        b.heading(675, "How the forecasts were checked")
        b.para(
            701,
            f"Tests used revised data with a one-month delay. Training ran through {month(first.training_end)}. {first.model_version} uses {first.calibration_n} calibration errors for the first horizon. "
            + (
                "US CPI forecasts are withheld because of gaps in the price series."
                if c == "USA" and "usa_cpi" not in targets
                else "Inflation compares the national CPI with the same month one year earlier."
                if c == "IND"
                else "An annual change compares the same month one year earlier."
            ),
            limit=5,
        )


def scenario(b, result, review_day):
    b.page("United States   /   Scenario Studio", "Changing one assumption")
    spec = result.spec
    rows = result.steps
    name = "Overnight interest rate" if spec.variable == "funds" else "Payroll growth"
    b.para(
        131,
        f"{name} changes by {', '.join(fmt(v, 3) for v in spec.pp)} percentage points, starting {spec.implementation}. This {spec.kind} experiment holds other inputs to the same assumptions. It is not a causal estimate.",
    )
    b.heading(207, "Real GDP growth paths", "Year over year")
    b.plot(
        233,
        195,
        [quarter(r.quarter) for r in rows],
        [
            ("Baseline", [r.baseline.point for r in rows], TEAL),
            ("Scenario", [r.scenario.point for r in rows], CLAY),
        ],
    )
    b.table(
        452,
        ["Quarter", "Baseline", "Scenario", "Gap (pp)", "80% gap", "95% gap"],
        [
            (
                quarter(r.quarter),
                pct(r.baseline.point),
                pct(r.scenario.point),
                fmt(r.delta_pp.point, 4),
                band((r.delta_pp.lower80, r.delta_pp.upper80)),
                band((r.delta_pp.lower95, r.delta_pp.upper95)),
            )
            for r in rows
        ],
        [L + 6, 181, 254, 324, 434, R - 6],
    )
    b.para(
        620,
        f"The last simulated quarter differs from the baseline by {fmt(rows[-1].delta_pp.point, 4)} percentage points. The ranges allow for past errors and parameter variation. They cannot capture every unexpected event.",
    )
    cutoff_text = (
        f"Information cutoff {result.cutoff}. "
        if str(result.cutoff) != review_day.isoformat()
        else ""
    )
    b.para(
        716,
        cutoff_text
        + "The scenario holds the baseline assumptions fixed apart from the change specified above.",
        size=10,
    )


def outlook(b, s, c):
    b.page(NAMES[c] + "   /   IMF World Economic Outlook", "The longer view")
    start = s.day.year - 2
    end = s.day.year + 5
    b.para(
        131,
        "These annual numbers come from the IMF. They answer a different question from a monthly model forecast or a quarterly GDP nowcast. Each entry keeps its original publication status.",
    )
    for i, (name, key) in enumerate(
        [
            ("Real GDP growth", "real_gdp_growth"),
            ("Consumer inflation", "cpi_inflation"),
        ]
    ):
        group = s.db.outlook(c, key, start_year=start, end_year=end)
        top = 196 + i * 273
        b.heading(top, name, "Annual change")
        b.table(
            top + 14,
            ["Period", "Change", "Status", "Edition"],
            [
                (
                    (
                        "FY"
                        + str(r.period_start.year)
                        + "/"
                        + str(r.period_end.year)[-2:]
                        if c == "IND"
                        else str(r.period_label_native)
                    ),
                    pct(r.value),
                    r.record_class.replace("_", " "),
                    r.source_release_id.split("@")[-1][:10]
                    if r.source_release_id
                    else "-",
                )
                for r in group.rows
            ],
            [L + 7, 225, 396, R - 6],
        )
    b.para(
        728,
        (
            "India's fiscal year runs from April through March."
            if c == "IND"
            else "US reporting years run from January through December."
        )
        + " Only published readings represent observed history here. Estimates and projections may change with the next edition.",
        size=10,
    )


def evaluation(b, s, c):
    reg = s.registry
    models = sorted(
        (
            m
            for m in reg.models.values()
            if m.active and m.country == c and m.role in ("selected", "primary")
        ),
        key=lambda m: (m.target, m.stage or m.horizon),
    )
    rows = []
    example = None
    for m in models:
        baseline = next(
            (
                o
                for o in reg.models.values()
                if o.active
                and o.family == "persistence"
                and o.country == c
                and o.target == m.target
                and o.task == m.task
                and o.horizon == m.horizon
                and o.stage == m.stage
            ),
            None,
        )
        if not baseline:
            continue
        pair = compare(reg, m.model_id, baseline.model_id)
        a, z = pair.left_metrics, pair.right_metrics
        if m.horizon == 1 and m.inference_status != "missing" and not example:
            example = (m, pair)
        name = {
            "usa_cpi": "CPI",
            "ind_cpi": "CPI",
            "usa_ip": "Industry",
            "usa_unemployment": "Jobless rate",
            "real_gdp_yoy": "GDP",
        }[m.target]
        rows.append(
            (
                name,
                f"Stage {m.stage}" if m.stage else f"{m.horizon}m",
                m.family.replace("_", " "),
                a.n,
                fmt(a.mae, 3),
                fmt(z.mae, 3),
                fmt(a.bias, 3),
            )
        )
    b.page(NAMES[c] + "   /   Model Lab", "How far off were the estimates?")
    b.para(
        131,
        "The test compares models on the same dates against carrying the last reading forward. A smaller average miss is better. A positive bias means estimates tended to come in too high. All errors use percentage points.",
    )
    b.table(
        185,
        ["Target", "Lead", "Method", "Tests", "Avg. miss", "Carry-forward", "Bias"],
        rows,
        [L + 5, 171, 264, 310, 385, 475, R - 5],
        20,
    )
    if not example:
        b.para(525, "No matched monthly evaluation available.")
        return
    m, pair = example
    test = {
        (r.cutoff, r.target_period): r
        for r in reg.history[m.model_id]
        if r.split == "test"
    }
    samples = [test[p] for p in pair.periods]
    points = {r.target_period: r for r in samples}
    dates = [min(points)]
    while dates[-1] < max(points):
        dates.append(shift_month(dates[-1], 1))
    if len(rows) <= 5:
        b.heading(342, "Did the model improve on the simplest guess?")
        a, z = pair.left_metrics, pair.right_metrics
        choice = (
            "smaller" if a.mae < z.mae else "larger" if a.mae > z.mae else "the same"
        )
        b.para(
            371,
            f"Across {a.n} matched one-month tests, the model missed by {fmt(a.mae, 3)} percentage points on average. Keeping the last reading would have missed by {fmt(z.mae, 3)} points. The model's average error was {choice}. A different horizon can change the result.",
        )
    b.heading(478, TARGET[m.target], "One-month test")

    def values(attr):
        return [getattr(points[d], attr) if d in points else None for d in dates]

    labels = list(map(month, dates))
    b.plot(
        503,
        114,
        labels,
        [("Actual", values("actual"), TEAL), ("Backtest", values("prediction"), CLAY)],
    )
    b.plot(
        642,
        86,
        labels,
        [
            (
                "Error above or below the actual reading (percentage points)",
                values("error"),
                BLUE,
            )
        ],
        unit="",
    )
    b.para(
        752,
        "Monthly tests use revised data with a one-month delay. GDP tests use ALFRED replay where shown. Backtests simulate historical estimates. They were not issued on those dates.",
        size=9,
        leading=12,
    )


def sources(b, s, countries):
    b.page("Research notes   /   Data Observatory", "Sources and coverage")
    b.para(
        127,
        "Each provider publishes on its own schedule. A recent check can still leave an older reading in place. Charts leave gaps where observations are missing.",
    )
    selected = [
        x for x in s.coverage.values() if x.definition.country_iso3 in countries
    ]
    names = {"mospi-release": "MoSPI releases", "mospi": "MoSPI", "wdi": "World Bank"}
    rows = []
    for source in s.sources:
        key = source.provider
        group = [x for x in selected if x.definition.source == key]
        if group:
            rows.append(
                (
                    names.get(key, key.upper()),
                    source.mode.replace("_", " ").capitalize(),
                    len(group),
                    sum(x.freshness == "stale" for x in group),
                    sum(x.nulls for x in group),
                    max((x.end for x in group if x.end), default="-"),
                )
            )
    b.heading(186, "Coverage in this edition", "Original and derived series")
    bottom = b.table(
        201,
        ["Provider", "Access", "Series", "Stale", "Missing", "Last period*"],
        rows,
        [L + 6, 235, 294, 352, 430, R - 6],
        height=21,
    )
    next_y = b.para(
        bottom + 15,
        "* Latest reference period across the selected series. Individual series can end earlier. Missing counts refer to empty values in the data. Annual IMF outlooks appear separately.",
        size=9,
        leading=12,
    )
    b.heading(next_y + 23, "Definitions and sources")
    notes = []
    if "USA" in countries:
        notes.extend(
            [
                (
                    "US output and employment",
                    "BEA real GDP (GDPC1) and the BLS unemployment rate (UNRATE) come through FRED. ALFRED records earlier releases.",
                ),
                (
                    "US prices and production",
                    "BLS unadjusted CPI-U (CPIAUCNS), Federal Reserve industrial production (INDPRO) and overnight rates (FEDFUNDS) come through FRED.",
                ),
            ]
        )
    if "IND" in countries:
        notes.extend(
            [
                (
                    "India output and industry",
                    "MoSPI reports real GDP and industrial production on a 2022-23 base. The fiscal year starts in April.",
                ),
                (
                    "India prices and rates",
                    "MoSPI publishes the linked All India Combined CPI on a 2024 base. Category rates describe price changes. The RBI supplies the repo rate.",
                ),
            ]
        )
    notes.append(
        (
            "IMF World Economic Outlook",
            "The edition date identifies each annual estimate or projection. Fiscal balance and debt use published figures as a share of GDP.",
        )
    )
    notes.append(
        (
            "World Bank",
            "World Development Indicators supply annual growth and output per person in constant 2015 US dollars. Reporting months can differ by country.",
        )
    )
    y = next_y + 46
    for title, description in notes:
        b.dot(L + 3, y - 3, CLAY, 2.2)
        b.text(L + 14, y, title, 10, "Helvetica-Bold", TEAL)
        y = (
            b.para(
                y + 13,
                description,
                x=L + 14,
                width=R - L - 14,
                size=9.5,
                leading=11.5,
                limit=2,
            )
            + 10
        )
    b.line(L, y, R, y)
    b.para(
        y + 16,
        "Review source permissions before sharing. Estimates and scenarios are uncertain and provide no investment or policy recommendation.",
        size=9,
        leading=12,
    )


def fiscal(b, c, get):
    series = [
        get(f"imf.{c}.general_gov_{key}") for key in ("gross_debt", "net_lending")
    ]
    both = [{d.year: v for d, v in x.items() if v is not None} for x in series]
    shared = set.intersection(*(set(x) for x in both))
    if not shared:
        return
    year = max(shared)
    fiscal_year = c == "IND"

    def label(y):
        return f"FY{y}/{(y + 1) % 100:02}" if fiscal_year else str(y)

    b.page(NAMES[c] + "   /   Public finances", "The budget and the debt")
    b.para(
        128,
        f"In {label(year)}, gross government debt stood at {pct(both[0][year])} of GDP. The budget balance was {pct(both[1][year])} of GDP. Debt records accumulated obligations, while the balance covers just one year.",
    )
    years = list(range(year - 9, year + 1))
    for i, (heading, name, col) in enumerate(
        [
            ("How large is the outstanding debt?", "Gross debt", TEAL),
            ("Was the government a net borrower?", "Budget balance", CLAY),
        ]
    ):
        y = 205 + 232 * i
        b.heading(y, heading, "Share of GDP")
        b.plot(
            y + 24,
            175,
            list(map(label, years)),
            [(name, [both[i].get(t) for t in years], col)],
        )
    b.para(
        677,
        "A negative balance means the government needed to borrow. Debt as a share of GDP can fall even during a deficit if output grows faster than the stock of debt. Neither line on its own tells us how easily the debt can be serviced.",
    )
    b.para(
        758,
        "IMF World Economic Outlook   /   Published figures through the last year shared by both measures. "
        + (
            "April to March fiscal years."
            if fiscal_year
            else "January to December calendar years."
        ),
        size=9,
        leading=12,
    )


def pair_plot(b, y, rows, labels, first, second, unit="%"):
    b.plot(
        y,
        151,
        labels,
        [
            (first, [r.first for r in rows], TEAL),
            (second, [r.second for r in rows], CLAY),
        ],
        unit=unit,
    )


def comparisons_page(b, p):
    c = p.country
    b.page(NAMES[c] + "   /   Perspectives", "Growth across the economy")
    b.para(
        130,
        "Growth in total output can hide differences between sectors. And when the population grows, the amount produced per person can rise more slowly than the economy as a whole.",
    )
    b.heading(
        202,
        "Industry versus the whole economy",
        "Change from the same quarter a year earlier",
    )
    rows = p.industry[-20:]
    if rows:
        pair_plot(
            b,
            228,
            rows,
            [quarter(r.period, c) for r in rows],
            "Real GDP",
            "Industrial production",
        )
        final = rows[-1]
        b.para(
            400,
            f"In {quarter(final.period, c)}, annual GDP growth was {pct(final.first)} and industry growth was {pct(final.second)}. Industry compares complete three-month averages one year apart. The gap measures how much faster or slower industry grew than the whole economy.",
            size=10,
            leading=14,
        )
    else:
        b.para(231, "No complete industrial quarters match the GDP history.")
    b.heading(483, "Output per person", "Annual change")
    rows = p.per_person[-10:]
    if rows:
        pair_plot(
            b,
            511,
            rows,
            [str(r.period.year) for r in rows],
            "Real GDP",
            "Real GDP per person",
        )
        final = rows[-1]
        b.para(
            690,
            f"In {final.period.year}, the economy grew by {pct(final.first)} while output per person changed by {pct(final.second)}. Output per person is an average. It cannot tell us which households gained income.",
            size=10,
            leading=14,
        )
    else:
        b.para(514, "No comparable annual readings are available.")
    b.para(
        751,
        (
            "BEA and Federal Reserve via FRED"
            if c == "USA"
            else "MoSPI, 2022-23 base and April-March fiscal quarters"
        )
        + " for quarterly figures. Annual figures use World Bank WDI reporting years and constant 2015 US dollars per person.",
        size=9,
        leading=12,
    )


def experiments_page(b, p):
    a = p.assumptions
    b.page(NAMES[p.country] + "   /   What if", "Household and government budgets")
    b.para(
        130,
        "These illustrations test assumptions against published starting values. The household example follows historical prices. The public debt exercise holds growth and the fiscal balance fixed along each path.",
    )
    if p.budget:
        rows = p.budget.months
        start = rows[0]
        last = rows[-1]
        b.heading(
            194,
            "Could pay keep up with prices?",
            f"Starting monthly pay = 100   /   {a.years} years",
        )
        pair_plot(
            b,
            217,
            rows,
            [month(r.period) for r in rows],
            "Illustrative pay",
            "Same basket at CPI prices",
            unit="",
        )
        margin = last.first - last.second
        b.para(
            389,
            f"Start in {month(start.period)} spending {a.spending:g} of every 100 earned. With a {a.pay_raise:g}% annual pay change, the amount left in {month(last.period)} is {fmt(margin)}. To match the full change in prices, pay would have needed to grow by {pct(p.budget.break_even_raise)} a year. Gaps are excluded.",
            size=10,
            leading=14,
        )
    else:
        b.para(
            210, "The CPI endpoints needed for this budget comparison are unavailable."
        )
    d = p.debt
    if d:
        labels = [
            (
                f"FY{r.period.year}/{str(r.period.year + 1)[-2:]}"
                if p.country == "IND"
                else str(r.period.year)
            )
            for r in d.years
        ]
        b.heading(
            477,
            "How much would a different deficit matter?",
            "Gross debt as a share of GDP",
        )
        pair_plot(b, 502, d.years, labels, "Starting balance held", "Adjusted balance")
        b.para(
            678,
            f"The {labels[0]} starting balance was {pct(d.balance)} of GDP. With nominal GDP growing at {a.nominal_growth:g}% a year and the balance held at {pct(d.balance + a.balance_shift)} of GDP, the debt ratio ends at {pct(d.years[-1].second)}. Keeping the original balance puts it at {pct(d.years[-1].first)}.",
            size=10,
            leading=14,
        )
        b.para(
            750,
            "IMF published starting values only. Other changes in debt are excluded. The paths illustrate arithmetic and are not IMF or Meridian forecasts.",
            size=9,
            leading=12,
        )
    else:
        b.para(
            485, "No same-edition published debt and fiscal balance pair is available."
        )
