"""Named economic questions over the approved inventory."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from meridian.ingest.contracts import check

from .features import Statistic, _index, _stat, _window, summarize
from .reader import WEO, Reader, integer
from .supplements import IDS
from .types import Context, Reading

WDI = (
    "real_gdp_growth",
    "cpi_inflation",
    "unemployment_ilo",
    "real_gdp_per_capita",
    "current_account_share",
    "trade_share",
    "population",
    "life_expectancy_at_birth",
)
FISCAL = ("general_gov_gross_debt", "general_gov_net_lending")
US = (
    "real_gdp",
    "cpi_headline",
    "industrial_production",
    "nonfarm_payrolls",
    "unemployment",
    "effective_funds",
)
# Window size, minimum numeric slots, endpoint distance in native periods.
DEFAULTS = {
    "A": (10, 5, 3),
    "Q": (20, 8, 4),
    "M": (60, 24, 12),
    "W": (52, 26, 4),
    "fortnightly": (26, 13, 2),
    "D": (90, 45, 30),
}


@dataclass(frozen=True, slots=True)
class Cell:
    context: Context
    reading: Reading | None


@dataclass(frozen=True, slots=True)
class Panel:
    calendar: str
    cells: tuple[Cell, ...]
    rankable: bool
    caveat: str


@dataclass(frozen=True, slots=True)
class Comparison:
    indicator: str
    source: str
    year: int
    panels: tuple[Panel, ...]
    sample_count: int
    missing_countries: tuple[str, ...]
    missing_cells: tuple[Cell, ...]

    def highest(self, count=3):
        integer(count, 1, 10)
        check(len(self.panels) == 1 and self.panels[0].rankable, "no single comparable ranking group")
        return tuple(sorted(self.panels[0].cells, key=lambda c: -c.reading.value)[:count])


@dataclass(frozen=True, slots=True)
class Heat:
    context: Context
    target_year: int
    statistic: Statistic | None
    window: int
    minimum: int
    normalization: str = "within-country trailing sample z-score, target included"


def _countries(countries, allowed):
    group = tuple(allowed if countries is None else countries)
    check(
        1 <= len(group) <= len(allowed)
        and len(set(group)) == len(group)
        and all(c in allowed for c in group),
        "expected distinct approved ISO3 codes",
    )
    return group


def _panels(cells):
    groups = defaultdict(list)
    missing = []
    for cell in cells:
        d = cell.context.definition
        r = cell.reading
        if not r or not r.usable:
            missing.append(cell)
            continue
        labels = d.source == "wdi" or "year_label_only" in r.quality_flags
        key = (
            d.source,
            d.indicator,
            d.comparability_key,
            d.period_convention,
            d.frequency,
            d.price_basis,
            d.base_year,
            d.canonical_unit,
            d.scale,
            d.currency,
            d.seasonal_adjustment,
            d.transformation,
            r.period_start,
            r.period_end,
            r.source_release_id,
            r.record_class,
            labels,
        )
        groups[key].append(cell)
    panels = []
    for key, group in groups.items():
        labels = key[-1]
        caveat = (
            "Year labels only. National reporting months unverified."
            if labels
            else "One reporting convention, definition, period, status and edition."
        )
        panels.append(Panel(key[3], tuple(group), not labels and len(group) >= 2, caveat))
    return tuple(panels), tuple(missing)


class Research(Reader):
    def overview(self, country, *, as_of=None, series=None):
        """Default selection is explicit. Optional IDs allow vintage-only or other views."""
        check(country in self.countries, "unsupported country")
        if series is None:
            ids = [f"wdi.{country}.{i}" for i in WDI]
            ids.extend(f"imf.{country}.{i}" for i in FISCAL)
            ids.append(f"oecd.{country}.leading_indicator")
            if country == "USA":
                ids.extend("fred.USA." + i for i in US)
            if country == "IND":
                for kind, title in (
                    ("cpi", "cpi_headline"),
                    ("gdp", "real_gdp"),
                    ("iip", "iip_overall"),
                ):
                    # Always expose the exact ID. The statement and supplemental histories stay separate.
                    ids.append(
                        IDS[kind] if IDS[kind] in self._supplement else "mospi-release.IND." + title
                    )
                    if as_of is not None and IDS[kind] in self._supplement:
                        ids.append("mospi-release.IND." + title)
                ids.append("rbi.IND.repo_week_end")
        else:
            ids = list(series)
        check(1 <= len(ids) <= 32 and len(set(ids)) == len(ids), "expected 1-32 distinct series")
        result = {}
        for sid in ids:
            s = self._series(country, sid, as_of=as_of)
            window, minimum, trend = DEFAULTS[s.definition.frequency]
            result[sid] = summarize(s, window=window, minimum=minimum, trend_periods=trend)
        return result

    def compare(self, indicator, year, *, countries=None, source=None, as_of=None):
        """Annual reference-year table. No most-recent-per-country fallback."""
        integer(year, 1900, 2200)
        if source is None:
            source = "imf" if indicator in FISCAL else "wdi"
        check(
            (source == "wdi" and indicator in WDI) or (source == "imf" and indicator in WEO),
            "indicator outside approved annual scope",
        )
        cells = []
        for country in _countries(countries, self.countries):
            s = self._series(
                country,
                f"{source}.{country}.{indicator}",
                frequency="A",
                as_of=as_of,
                start=date(year, 1, 1),
                end=date(year, 12, 31),
            )
            check(
                len(s.rows) <= 1 and all(int(r.period_label_native) == year for r in s.rows),
                "ambiguous reference year",
            )
            cells.append(Cell(s.context, s.rows[0] if s.rows else None))
        panels, missing = _panels(cells)
        return Comparison(
            indicator,
            source,
            year,
            panels,
            len(cells) - len(missing),
            tuple(c.context.definition.country_iso3 for c in missing),
            missing,
        )

    def comparative_series(
        self, indicator, start_year, end_year, *, countries=None, source=None, as_of=None
    ):
        integer(start_year, 1900, 2200)
        integer(end_year, start_year, min(2200, start_year + 49))
        group = _countries(countries, self.countries)
        return tuple(
            self.compare(indicator, year, countries=group, source=source, as_of=as_of)
            for year in range(start_year, end_year + 1)
        )

    def heatmap(
        self,
        year,
        *,
        countries=None,
        indicators=("real_gdp_growth", "cpi_inflation", "unemployment_ilo", "trade_share"),
        window=10,
        minimum=8,
        as_of=None,
    ):
        integer(year, 1900, 2200)
        _window(window, minimum)
        check(
            1 <= len(indicators) <= len(WDI)
            and len(set(indicators)) == len(indicators)
            and set(indicators) <= set(WDI),
            "expected distinct WDI indicators",
        )
        result = {}
        for country in _countries(countries, self.countries):
            for name in indicators:
                s = self._series(country, f"wdi.{country}.{name}", end=date(year, 12, 31), as_of=as_of)
                idx = _index(s)
                t = date(year, 1, 1)
                stat = _stat(idx, t, "A", window, minimum) if t in idx else None
                result[s.definition.series_id] = Heat(s.context, year, stat, window, minimum)
        return result
