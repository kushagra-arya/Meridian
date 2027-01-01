"""Read-only national CPI panels. Release cells are reviewed snapshots, never a standing weight table."""

import csv
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import yaml
from pydantic import model_validator

from meridian.analytics import Research
from meridian.backfill.archive import read
from meridian.ingest.contracts import check, digest, identity, shift_month
from meridian.pit.india_extension import read_india
from meridian.warehouse.build import resolve
from meridian.warehouse.catalog import connect
from meridian.warehouse.derive import ratio
from meridian.warehouse.reports import records

from .accounting import (
    Basket,
    Item,
    Reconciliation,
    Record,
    Weight,
    reconcile,
    validate_selection,
)

CONFIG = Path("config/cpi_baskets.yaml")
CELLS = Path("config/cpi_release_cells.csv")


class Rate(Record):
    code: str
    name: str
    level: D | None
    yoy: D | None
    mom: D | None
    published_yoy: D | None = None
    published_mom: D | None = None
    yoy_difference_pp: D | None = None
    yoy_change_pp: D | None = None
    mom_change_pp: D | None = None
    current_move_pp: D | None = None
    base_effect_pp: D | None = None
    same_sign_yoy_months_12: int | None = None
    weight: Weight | None = None
    contribution_pp: D | None = None
    contribution_change_pp: D | None = None
    observation_id: str | None = None
    source: str

    @model_validator(mode="after")
    def identity(self):
        if self.base_effect_pp is not None:
            check(abs(self.current_move_pp + self.base_effect_pp - self.yoy_change_pp) < D("1e-14"))
        return self


class Month(Record):
    period: date
    basket: Basket
    headline: Rate
    components: tuple[Rate, ...]
    comparison: str = "YoY"
    status: str
    methodology: str
    attribution: str
    weight_vintage: str | None
    release_url: str | None
    release_status: str
    warehouse_weight_percent: D | None
    reconciliation: Reconciliation
    flags: tuple[str, ...]

    @model_validator(mode="after")
    def consistency(self):
        r = self.reconciliation
        check(r.status == self.status and len(self.components) == r.category_count)
        check(all(x.contribution_pp == r.effects_pp.get(x.code) for x in self.components))
        if r.total_pp is not None:
            check(
                sum(r.effects_pp.values()) == r.total_pp
                and self.headline.yoy - r.total_pp == r.residual_pp
            )
        return self


class SeriesPoint(Record):
    period: date
    rate: Rate


class Panel(Record):
    version: str
    snapshot_id: str
    evidence_hash: str
    snapshot_day: date
    country: str
    hierarchy: dict[str, str | None]
    documentation: str
    threshold_pp: D
    history: tuple[Month, ...]
    standalone: dict[str, tuple[SeriesPoint, ...]]
    supported_yoy: tuple[date, ...]
    supported_mom: tuple[date, ...] = ()


def rates(values, t):
    def growth(lag, offset=0):
        return ratio(values.get(shift_month(t, -offset)), values.get(shift_month(t, -offset - lag)))

    y, m = growth(12), growth(1)
    py, pm = growth(12, 1), growth(1, 1)
    out = {"level": values.get(t), "yoy": y, "mom": m}
    if m is not None and pm is not None:
        out["mom_change_pp"] = m - pm
    if y is not None:
        duration = 0
        for offset in range(12):
            v = growth(12, offset)
            if v is None or v * y <= 0:
                break
            duration += 1
        out["same_sign_yoy_months_12"] = duration
    if y is not None and py is not None:
        lag = values[shift_month(t, -1)]
        den = values[shift_month(t, -12)]
        old = values[shift_month(t, -13)]
        out.update(
            yoy_change_pp=y - py,
            current_move_pp=100 * (values[t] - lag) / den,
            base_effect_pp=100 * lag * (1 / den - 1 / old),
        )
    return out


def reading(values, t, code, name, source, *, published=None, observation_id=None, weight=None):
    data = rates(values, t)
    if published:
        for field in ("yoy", "mom"):
            if not published[field]:
                continue
            reported = D(published[field])
            data["published_" + field] = reported
            if data[field] is None:
                check(field == "yoy" and published["country"] == "IND")
                data[field] = reported
            else:
                check(abs(data[field] - reported) <= D("0.05"), "published CPI rate differs")
                if field == "yoy":
                    data["yoy_difference_pp"] = data[field] - reported
    return Rate(
        code=code, name=name, source=source, observation_id=observation_id, weight=weight, **data
    )


def load_cells(cfg):
    out = {}
    with CELLS.open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            country, month, code = (row[k] for k in ("country", "month", "code"))
            check(country in ("USA", "IND") and month in cfg[country]["releases"])
            group = out.setdefault((country, month), {})
            check(code not in group and code in cfg[country]["nodes"] and D(row["level"]) > 0)
            check(bool(row["effect_pp"]) == (country == "USA" and code != "SA0"))
            group[code] = row
    for country in ("USA", "IND"):
        spec = cfg[country]
        for m in spec["releases"]:
            group = out[country, m]
            check(set(group) == set(spec["nodes"]) and D(group[spec["headline"]]["percent"]) == 100)
    return out


class Inflation:
    def __init__(self):
        self.cfg = yaml.safe_load(CONFIG.read_bytes())
        self.cells = load_cells(self.cfg)
        self.db = Research(verify_archive=True)
        folder, meta = resolve()
        check(meta["snapshot_id"] == self.db.snapshot_id)
        with connect(folder) as db:
            weights = records(db, "SELECT * FROM cpi_weights")
        self.weights = {(r["series_id"], r["valid_from"]): r for r in weights}
        check(len(self.weights) == len(weights))
        self.audit = {r["id"]: r for r in read(Path("reports/audit_evidence.json"))}
        self.limit = D(self.cfg["residual_limit_pp"])
        self.evidence_hash = identity(self.cfg, digest(CELLS.read_bytes()))
        self._panels = {}

    def _series(self, country, sid, code, base, adjustment):
        s = self.db.series(
            country, sid, frequency="M", transformation="native", as_of=self.db.review_day
        )
        d = s.definition
        check(
            s.total == len(s.rows) > 0
            and d.base_year == base
            and d.provider_series_id == code
            and d.seasonal_adjustment == adjustment
            and d.measure_kind == "index",
            "incompatible CPI metadata",
        )
        check(
            all(
                r.record_class in ("published", "provisional", "provider_latest", "missing")
                for r in s.rows
            )
        )
        return {r.period_start: r for r in s.rows}

    def _standalone(self, spec):
        result = {}
        published = {date.fromisoformat(r["period_start"]): r for r in read_india("cpi")}
        for key, title in (
            ("legacy", "Combined Consumer Food Price Index, 2012 base"),
            ("current", "Combined general CPI, 2024 current basket"),
        ):
            meta = spec[key]
            sid = meta["series"]
            rows = self._series("IND", sid, meta["code"], meta.get("base", spec["base"]), "unknown")
            start = date.fromisoformat(meta.get("start", "1900-01-01"))
            levels = {t: r.value for t, r in rows.items() if r.usable and t >= start}
            points = []
            for t in levels:
                rate = reading(
                    levels, t, meta["code"], title, sid, observation_id=rows[t].observation_id
                )
                if key == "current":
                    raw = published[t]
                    check(
                        raw["version"] == "Current" and raw["raw_payload_id"] == rows[t].raw_payload_id
                    )
                    reported = raw["source_row"]["inflation"]
                    if reported and rate.yoy is not None:
                        rate = rate.model_copy(
                            update={
                                "published_yoy": D(reported),
                                "yoy_difference_pp": rate.yoy - D(reported),
                            }
                        )
                points.append(SeriesPoint(period=t, rate=rate))
            result[sid] = tuple(points)
        return result

    def _month(self, t, spec, basket, series, levels, parents, expected):
        country = basket.country
        usa = country == "USA"
        key = t.strftime("%Y-%m")
        cells = self.cells.get((country, key), {})
        root = spec["headline"]
        url = spec["releases"].get(key)
        vintage = None
        flags = []
        if usa and cells:
            vintage = "BLS CPI-U Table 7 " + key
            flags.append("prior_month_relative_importance_is_context_only")
        elif not usa:
            ref = self.audit[url]
            check(ref["http"] == 200)
            url = ref["url"]
            vintage = series[root][t].source_release_id
            flags += [
                "provisional",
                "reference_month_weights_only",
                "official_rates_no_matched_division_denominators",
            ]
        else:
            flags.append("no_reviewed_annual_effects")
        items = []
        outputs = {}
        archive_share = D(0)
        for code, (_, name, sid, _) in spec["nodes"].items():
            cell = cells.get(code)
            row = series[code].get(t) if sid else None
            if not sid and not cell:
                continue
            values = levels.get(code, {})
            weight = None
            effect = None
            if cell:
                reference = {t: D(cell["level"])}
                if usa:
                    reference.update(
                        {
                            shift_month(t, -12): D(cell["prior_year"]),
                            shift_month(t, -1): D(cell["prior_month"]),
                        }
                    )
                if sid:
                    check(
                        all(values.get(d) == v for d, v in reference.items()),
                        "release and archive levels disagree",
                    )
                    if not usa:
                        check(
                            row.raw_payload_id == ref["sha256_read"]
                            and row.source_release_id == vintage
                            and row.status == "provisional"
                        )
                else:
                    values = levels[code] if usa else reference
                    check(all(values.get(d) == v for d, v in reference.items()))
                if code != root:
                    month = shift_month(t, -1) if usa else t
                    end = shift_month(month, 1) - timedelta(days=1)
                    percent = D(cell["percent"])
                    wid = None
                    if not usa and sid:
                        w = self.weights[sid, t]
                        check(
                            w["valid_to"] == end
                            and w["category_code"] == code
                            and w["country_iso3"] == "IND"
                            and w["geography"] == "All India"
                            and w["sector"] == "Combined"
                            and w["base_year"] == basket.base
                            and w["reference_month_only"]
                            and w["source_release_id"] == vintage
                            and w["weight_percent"] == percent
                            and w["raw_payload_id"] == row.raw_payload_id
                            and w["run_id"] == row.run_id
                        )
                        wid = w["weight_id"]
                        archive_share += percent
                    weight = Weight(
                        basket=basket,
                        code=code,
                        percent=percent,
                        kind="relative_importance" if usa else "reference_only",
                        vintage=vintage,
                        valid_from=month,
                        valid_to=end,
                        source=url,
                        weight_id=wid,
                    )
                    effect = D(cell["effect_pp"]) if cell["effect_pp"] else None
            rate = reading(
                values,
                t,
                code,
                name,
                sid or url,
                published=cell,
                weight=weight,
                observation_id=row.observation_id if row else None,
            )
            outputs[code] = rate
            if code != root:
                items.append(
                    Item(
                        basket=basket,
                        code=code,
                        current=rate.level,
                        previous=values.get(shift_month(t, -12)),
                        weight=weight,
                        effect=effect,
                        release=vintage,
                        effect_period=t if effect is not None else None,
                    )
                )
        head = outputs.pop(root)
        result = reconcile(
            basket,
            parents,
            expected,
            items,
            t,
            12,
            head.level,
            levels[root].get(shift_month(t, -12)),
            self.limit,
            release=vintage,
            official=head.published_yoy,
        )
        return Month(
            period=t,
            basket=basket,
            headline=head,
            components=tuple(
                rate.model_copy(update={"contribution_pp": result.effects_pp.get(code)})
                for code, rate in outputs.items()
            ),
            status=result.status,
            methodology="BLS Table 7 unadjusted 12-month effects"
            if usa and cells
            else "descriptive indices and rates only",
            attribution="BLS / FRED" if usa else "MoSPI NSO Annex I Combined",
            weight_vintage=vintage,
            release_url=url,
            release_status="published" if usa else "provisional",
            warehouse_weight_percent=archive_share if not usa else None,
            reconciliation=result,
            flags=tuple(flags) + result.flags,
        )

    def history(self, country):
        check(country in ("USA", "IND"), "no reviewed CPI basket")
        if country in self._panels:
            return self._panels[country]
        spec = self.cfg[country]
        usa = country == "USA"
        basket = Basket(
            country=country,
            scope=spec["scope"],
            definition=spec["basket"],
            base=spec["base"],
            adjustment=spec["adjustment"],
            formula="bls_effects" if usa else "descriptive",
        )
        parents = {code: v[0] for code, v in spec["nodes"].items()}
        expected = [code for code, p in parents.items() if p == spec["headline"]]
        validate_selection(parents, expected)
        check(len(expected) == (3 if usa else 12))
        series = {
            k: self._series(country, sid, code, basket.base, basket.adjustment)
            for k, (_, _, sid, code) in spec["nodes"].items()
            if sid
        }
        levels = {k: {t: r.value for t, r in cells.items() if r.usable} for k, cells in series.items()}
        if usa:
            # Core exists only in the reviewed BLS statements. Check repeated Table 1 cells.
            core = levels["SA0L1E"] = {}
            for label in spec["releases"]:
                t = date.fromisoformat(label + "-01")
                x = self.cells[country, label]["SA0L1E"]
                for lag, field in ((0, "level"), (1, "prior_month"), (12, "prior_year")):
                    val = D(x[field])
                    check(core.setdefault(shift_month(t, -lag), val) == val, "conflicting core levels")
        months = []
        for t in series[spec["headline"]]:
            m = self._month(t, spec, basket, series, levels, parents, expected)
            if (
                months
                and months[-1].period == shift_month(t, -1)
                and m.status == months[-1].status == "official_effects_reconciled"
            ):
                previous = months[-1].reconciliation.effects_pp
                m = m.model_copy(
                    update={
                        "components": tuple(
                            r.model_copy(
                                update={"contribution_change_pp": r.contribution_pp - previous[r.code]}
                            )
                            for r in m.components
                        )
                    }
                )
            months.append(m)
        self._panels[country] = Panel(
            version=self.cfg["version"],
            snapshot_id=self.db.snapshot_id,
            evidence_hash=self.evidence_hash,
            snapshot_day=self.db.review_day,
            country=country,
            hierarchy=parents,
            documentation=spec["method"],
            threshold_pp=self.limit,
            history=months,
            standalone={} if usa else self._standalone(spec),
            supported_yoy=tuple(m.period for m in months if m.status == "official_effects_reconciled"),
        )
        return self._panels[country]

    def month(self, country, period):
        t = date.fromisoformat(period) if isinstance(period, str) else period
        result = next((m for m in self.history(country).history if m.period == t), None)
        check(result is not None, "no reviewed CPI observation for this period")
        return result
