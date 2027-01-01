"use client"
import { useState } from "react"
import {
  ArrowDownRight,
  ArrowUpRight,
  ArrowRight,
  CalendarDays,
  History,
  Minus,
} from "lucide-react"
import {
  useQuery,
  useWork,
  Wait,
  Select,
  Seg,
  Flag,
  Header,
  Country,
  Section,
  Table,
  LinkTo,
  Note,
  Empty,
  Methods,
  Status,
  Stats,
} from "@/lib/ui"
import { S, all, request, series } from "@/lib/api"
import {
  countries,
  annual,
  metrics,
  pct,
  pp,
  period,
  fmt,
  shift,
  economies,
  seriesGrid,
  title,
  category,
  label,
  palette,
  axisDates,
  val,
  fiscal,
  num,
  sources,
  freq,
} from "@/lib/format"
import { explainSeries, rateReading, readingStory } from "@/lib/stories"
import { Chart, Spark } from "@/lib/chart"

const years = ["1Y", "3Y", "5Y", "10Y", "All"]
function lastDates(ds: string[], range: string) {
  return range === "All" ? ds : ds.filter((d) => d > shift(ds.at(-1)!, -12 * parseInt(range)))
}
export function Overview() {
  const w = useWork(),
    c = w.country
  const ids = metrics[c === "USA" ? "USA" : "IND"]
  const labels =
    c === "USA"
      ? ["Real GDP growth", "CPI inflation", "Unemployment", "Fed funds rate"]
      : ["Real GDP growth", "CPI inflation", "Industrial production", "Repo rate"]
  const [range, setRange] = useState("5Y")
  const start = range === "All" ? undefined : shift(w.health!.review_day, -12 * parseInt(range) - 3)
  const q = useQuery(c + range, async (s) => Promise.all(ids.map((id) => series(id, s, { start }))))
  const [view, setView] = useState("growth")
  const data = q.data
  const [g, inf] = data || []
  const first = view === "growth" ? g : data?.[2]
  const frequency = first?.context.definition.frequency || "Q"
  const quarterly = frequency === "Q"
  const grid = first ? seriesGrid(first) : { dates: [], values: [] }
  const dates = lastDates(grid.dates, range)
  const mapping = new Map(inf?.rows.map((r) => [r.period_start, val(r)]))
  const names = ["GDP growth", "CPI inflation"]
  return (
    <>
      <Header title="Economic overview">
        <span className="date-label">
          <CalendarDays />
          Data as of {period(w.health?.review_day)}
        </span>
        <Country />
      </Header>
      <Wait q={q} height={475}>
        {data && (
          <>
            <div className="panel kpis">
              {data.map((s, i) => (
                <Kpi
                  key={i}
                  s={s}
                  name={labels[i]}
                  color={[palette[0], palette[1], palette[3], palette[2]][i]}
                />
              ))}
            </div>
            <div className="split overview-main">
              <Section
                title={
                  <Select
                    label="Overview comparison"
                    value={view}
                    options={{
                      growth: "Growth & inflation",
                      other: labels[2] + " & inflation",
                    }}
                    onChange={setView}
                  />
                }
                className="main-chart"
                actions={<Seg value={range} label="Chart history" options={years} onChange={setRange} />}
              >
                <Chart
                  title="Economic overview"
                  story={
                    rateReading(
                      grid.values.slice(-dates.length),
                      view === "growth" ? "GDP growth" : labels[2] + (c === "IND" ? " growth" : ""),
                    ) +
                    " " +
                    (view === "growth"
                      ? "The growth line tracks how much more the economy produced than a year earlier. The inflation line shows how much more households paid for a typical basket at the end of each quarter."
                      : c === "USA"
                        ? "One line tracks the share of the workforce without a job. The other shows how quickly prices rose over the past year, so you can see whether pressure on household budgets eased as hiring changed."
                        : "The two lines compare production and consumer prices with a year earlier. A rise in production alongside lower inflation means output grew faster while price pressures eased.")
                  }
                  height={266}
                  dates={dates}
                  freq={frequency}
                  fiscal={c === "IND" && quarterly}
                  unit="%"
                  traces={[
                    {
                      name:
                        (view === "growth" ? names[0] : labels[2]) +
                        (view === "other" && c === "USA" ? "" : " YoY"),
                      values: grid.values.slice(-dates.length),
                      end: true,
                      fill: true,
                    },
                    {
                      name: names[1] + " YoY",
                      values: dates.map((t) => mapping.get(quarterly ? shift(t, 2) : t) ?? null),
                      end: true,
                    },
                  ]}
                />
                <div className="chartfoot">
                  <span>
                    {c === "USA"
                      ? view === "growth"
                        ? "BEA & BLS via FRED"
                        : "BLS via FRED"
                      : "MoSPI · All India"}{" "}
                    · {quarterly ? "Quarterly, quarter-end CPI" : freq[frequency]}
                  </span>
                  <button
                    className="textlink"
                    onClick={() => w.go("explorer", c, first?.context.definition.series_id)}
                  >
                    Explore series <ArrowUpRight />
                  </button>
                </div>
              </Section>
              {c === "USA" ? <Signals /> : <Outlook country={c} />}
            </div>
          </>
        )}
      </Wait>
      <div className="split bottom-grid">
        <Heatmap />
        <Revisions compact />
      </div>
    </>
  )
}
function Kpi({ s, name, color }: { s: S["Series"]; name: string; color: string }) {
  const w = useWork(),
    d = s.context.definition,
    latest = s.context.latest_valid
  const { dates, values } = seriesGrid(s)
  const idx = dates.indexOf(latest?.period_start || "")
  const prev = values[idx - 1],
    current = val(latest ?? undefined)
  const diff = prev != null && current != null ? current - prev : null
  const Arrow = diff === null || diff === 0 ? Minus : diff > 0 ? ArrowUpRight : ArrowDownRight
  const yoy = d.measure_kind === "percent_change"
  return (
    <button
      className="kpi"
      onClick={() => w.go("explorer", d.country_iso3, d.series_id)}
      title={d.attribution + " · " + d.canonical_unit}
    >
      <span className="kpi-heading">
        {name}
        {yoy && <small>YoY</small>}
      </span>
      <div className="kpi-center">
        <b>
          {fmt(current)}
          <em>%</em>
        </b>
        <Spark values={values.slice(d.frequency === "Q" ? -16 : -26)} color={color} />
      </div>
      <div className="kpi-meta">
        <span className={diff === null || diff === 0 ? "neutral" : diff > 0 ? "up" : "down"}>
          {diff === null ? (
            <span title="Previous period unavailable">No prior value</span>
          ) : (
            <>
              <Arrow />
              {pp(diff)}
            </>
          )}
        </span>
        <span>
          {period(d.frequency === "W" ? latest?.period_end : latest?.period_start, d.frequency, fiscal(d))}
        </span>
      </div>
      <span className="kpi-guide">
        {
          (
            {
              "CPI inflation": "How much consumer prices changed",
              "Real GDP growth": "How fast the economy grew",
              Unemployment: "Share of the workforce out of work",
              "Industrial production": "How much industrial output changed",
              "Fed funds rate": "Overnight borrowing cost for banks",
              "Repo rate": "Cost of borrowing from the central bank",
            } as Record<string, string>
          )[name]
        }
      </span>
      {latest?.record_class === "estimate" && <small className="amber">Estimate</small>}
      {s.context.freshness === "stale" && <small className="amber">Stale</small>}
    </button>
  )
}
function Signals() {
  const q = useQuery("pulse", (s) => request("regimes", {}, s))
  const now = useQuery("now", (s) => request("nowcasts", { country: "USA" }, s))
  const r = q.data?.current
  const result = now.data?.[0]?.result
  const n = result && "quarter" in result ? result : null
  const band = n?.intervals[0]
  return (
    <div className="signals">
      <Section title="GDP nowcast" actions={<LinkTo page="nowcasting" />}>
        <Wait q={now} height={92}>
          {n ? (
            <>
              <div className="signal-value">
                <b>{pct(n.point)}</b>
                <span>{period(n.quarter, "Q")} · YoY</span>
              </div>
              {band && band.lower != null && band.upper != null && (
                <>
                  <div className="track">
                    <i
                      style={{
                        left: ((n.point - band.lower) / (band.upper - band.lower)) * 100 + "%",
                      }}
                    />
                  </div>
                  <div className="endpoints">
                    <span>{pct(band.lower)}</span>80% interval
                    <span>{pct(band.upper)}</span>
                  </div>
                </>
              )}
              <div className="vintage">
                <span>Experimental</span>
                <span>ALFRED · {period(n.cutoff)}</span>
              </div>
              <p className="kpi-guide">
                The dot marks estimated growth. The range shows the uncertainty around it.
              </p>
            </>
          ) : (
            <Empty title="Nowcast unavailable" />
          )}
        </Wait>
      </Section>
      <Section title="Economic regime" actions={<LinkTo page="regimes" />}>
        <Wait q={q} height={80}>
          {r && (
            <>
              <div className="regime-summary">
                <div>
                  <h3 className="amber">{title(r.rule || "Unclassified")}</h3>
                  <span className="muted">{period(r.start, "Q")} · Rules-based</span>
                  <div className="directions">
                    {r.growth_change != null && r.inflation_change != null && (
                      <>
                        Growth {r.growth_change > 0 ? "↑" : r.growth_change < 0 ? "↓" : "→"} <em>/</em>{" "}
                        Inflation {r.inflation_change > 0 ? "↑" : r.inflation_change < 0 ? "↓" : "→"}
                      </>
                    )}
                  </div>
                </div>
                <MiniQuad state={r.rule} />
              </div>
              <p className="kpi-guide">
                The right side means growth picked up. The top row means inflation rose.
              </p>
            </>
          )}
        </Wait>
      </Section>
    </div>
  )
}
function MiniQuad({ state }: { state?: string | null }) {
  return (
    <div className="mini-quad" aria-hidden="true">
      {[
        "inflationary_slowdown",
        "inflationary_expansion",
        "disinflationary_slowdown",
        "disinflationary_expansion",
      ].map((x) => (
        <div key={x} className={x === state ? "marked" : ""} />
      ))}
    </div>
  )
}
export function Outlook({ country, asOf }: { country: string; asOf?: string }) {
  const q = useQuery("weo" + country + asOf, (s) =>
    request(
      "outlooks",
      {
        country,
        indicator: "real_gdp_growth",
        start_year: 2023,
        end_year: 2031,
        as_of: asOf || undefined,
      },
      s,
    ),
  )
  const d = q.data
  return (
    <Section title="IMF outlook" sub="Annual real GDP growth · WEO">
      <Wait q={q}>
        {d && (
          <>
            <div className="tiny mb-3">
              Edition · {d.edition?.split("@").at(-1)?.slice(0, 10) || "Unavailable"}
            </div>
            <Table
              caption="IMF annual outlook"
              headers={["Year", "YoY", "Class"]}
              rows={d.rows
                .slice(0, 5)
                .map((r) => [
                  period(r.period_start, "A", fiscal(d.definition)),
                  pct(r.value),
                  <span className={r.record_class === "projection" ? "amber" : ""}>
                    {title(r.record_class)}
                  </span>,
                ])}
            />
            <div className="sub mt-3">External IMF projections · {d.definition.period_convention}</div>
          </>
        )}
      </Wait>
    </Section>
  )
}
const heatKeys = [
  "real_gdp_growth",
  "cpi_inflation",
  "unemployment_ilo",
  "trade_share",
  "current_account_share",
]
export function Heatmap() {
  const w = useWork()
  const [year, setYear] = useState("2024")
  const q = useQuery("heat" + year, (s) =>
    Promise.all(heatKeys.map((indicator) => request("comparisons", { indicator, year }, s))),
  )
  const maps = q.data?.map(
    (d) =>
      new Map(
        d.panels
          .flatMap((p) => p.cells)
          .map((c) => [c.context.definition.country_iso3, num(c.reading?.value)]),
      ),
  )
  return (
    <Section
      title="Annual comparison"
      actions={
        <>
          <Select
            label="Annual snapshot year"
            value={year}
            onChange={setYear}
            options={Object.fromEntries(Array.from({ length: 6 }, (_, i) => [2025 - i, String(2025 - i)]))}
          />
          <LinkTo page="compare" />
        </>
      }
    >
      <Wait q={q}>
        {maps && (
          <>
            <Table
              caption="World Bank annual indicators"
              headers={["Economy", "GDP YoY", "Inflation", "Jobless¹", "Trade", "CA / GDP"]}
              rows={countries.map((c) => [
                <button className="flag-label" onClick={() => w.go("explorer", c)}>
                  <Flag country={c} />
                  {economies[c]}
                </button>,
                ...maps.map((m) => <Heat v={m.get(c)} sample={Array.from(m.values())} />),
              ])}
            />
            <div className="caption">
              WDI · Annual labels, % · Trade and current account as % of GDP. ¹ ILO estimates. Stronger
              shading marks the higher value in each column. National calendars may differ.
            </div>
          </>
        )}
      </Wait>
    </Section>
  )
}
function Heat({ v, sample }: { v: number | null | undefined; sample: (number | null)[] }) {
  const a = sample.filter((n) => n != null),
    min = Math.min(...a),
    max = Math.max(...a)
  const t = v == null ? 0 : (v - min) / (max - min || 1)
  return (
    <span
      className="heat"
      style={{
        background:
          v == null ? "transparent" : "color-mix(in srgb, var(--heat-to) " + 100 * t + "%, var(--heat-from))",
      }}
    >
      {fmt(v, 2)}
    </span>
  )
}
export function Revisions({ compact = false }: { compact?: boolean }) {
  const [sid, set] = useState("alfred.USA.real_gdp")
  const q = useQuery("revs" + sid, (s) => all("revisions", { series_id: sid }, s))
  const rows =
    q.data &&
    [...q.data].sort(
      (a, b) => b.known_by.localeCompare(a.known_by) || b.period_start.localeCompare(a.period_start),
    )
  const gdp = sid.endsWith("gdp")
  return (
    <Section
      title={compact ? "Recent US revisions" : "Revision lineage"}
      sub={"ALFRED · US " + (gdp ? "real GDP · bn chained USD, SAAR" : "payrolls · thousand persons")}
      actions={
        compact ? (
          <LinkTo page="observatory" />
        ) : (
          <Select
            label="Revision series"
            options={{
              "alfred.USA.real_gdp": "Real GDP",
              "alfred.USA.nonfarm_payrolls": "Payrolls",
            }}
            value={sid}
            onChange={set}
          />
        )
      }
    >
      <Wait q={q}>
        {rows &&
          (compact ? (
            <div className="feed">
              {rows.slice(0, 3).map((r) => (
                <div key={r.event_id}>
                  <span>
                    <History />
                    {period(r.period_start, "Q")}
                  </span>
                  <small>{period(r.known_by)}</small>
                  <div>
                    {fmt(r.before_value, 3)} <ArrowRight />
                    {fmt(r.after_value, 3)}
                  </div>
                </div>
              ))}
              <div className="caption">Dates show sampled information cuts.</div>
            </div>
          ) : (
            <Table
              caption="Historical changes"
              headers={["Known by", "Period", "Previous", "Revised", "Prior vintage", "New vintage"]}
              rows={rows.map((r) => [
                period(r.known_by),
                period(r.period_start, gdp ? "Q" : "M"),
                fmt(r.before_value, 3),
                fmt(r.after_value, 3),
                r.before_release,
                r.after_release,
              ])}
            />
          ))}
      </Wait>
    </Section>
  )
}
export function Explore() {
  const w = useWork(),
    c = w.country
  const cat = useQuery("cat" + c, (s) => all("series", { country: c }, s))
  const defs = cat.data?.map((r) => r.definition) ?? []
  const initial = (w.id?.split(".")[1] === c && w.id) || metrics[c === "USA" ? "USA" : "IND"][0]
  const [sid, setSid] = useState(initial),
    [group, setGroup] = useState("All"),
    [range, setRange] = useState("5Y"),
    [asOf, setAsOf] = useState("")
  const visible = defs.filter((d) => group === "All" || d.frequency === group)
  const coverage = cat.data?.find(({ definition }) => definition.series_id === sid)
  const ranges = coverage?.definition.frequency === "D" ? ["1Y", "3Y", "5Y"] : years
  const activeRange = ranges.includes(range) ? range : "5Y"
  const end = [coverage?.end, asOf].filter(Boolean).sort()[0] || w.health!.review_day
  const start = activeRange === "All" ? undefined : shift(end, -12 * parseInt(activeRange))
  const q = useQuery(coverage ? JSON.stringify([sid, asOf, start]) : null, (s) =>
    series(sid, s, { as_of: asOf || undefined, start }),
  )
  const data = q.data,
    d = data?.context.definition
  const grid = data && seriesGrid(data)
  const dates = grid ? lastDates(grid.dates, activeRange) : []
  const r = data?.context.latest_valid
  return (
    <>
      <Header title="Country Explorer">
        <Country />
      </Header>
      <div className="filters">
        <Select
          label="Frequency"
          value={group}
          onChange={(f) => {
            setGroup(f)
            setSid(defs.find((x) => f === "All" || x.frequency === f)!.series_id)
          }}
          options={Object.fromEntries(
            ["All", ...new Set(defs.map((d) => d.frequency))].map((k) => [k, freq[k] || "All frequencies"]),
          )}
        />
        <Select
          label="Indicator and transformation"
          options={Object.fromEntries(visible.map((d) => [d.series_id, category(d)]))}
          value={sid}
          onChange={setSid}
        />
        <label className="dateinput">
          As of
          <input
            type="date"
            aria-label="Information cutoff"
            max={w.health?.review_day}
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
          />
        </label>
        {asOf && (
          <button className="textlink" onClick={() => setAsOf("")}>
            Latest
          </button>
        )}
      </div>
      <Wait q={cat}>
        {cat.data && !coverage && (
          <Empty title="Series unavailable" text="Choose an approved indicator from the catalogue." />
        )}
        <Wait q={q}>
          {d && grid && data && (
            <>
              <Section
                title={label(d.indicator)}
                sub={d.attribution + " · " + d.provider_series_id}
                actions={<Seg label="Date range" options={ranges} value={activeRange} onChange={setRange} />}
              >
                {r && (
                  <Stats
                    items={[
                      [
                        "Latest reading",
                        fmt(r.value, 3, d.canonical_unit.startsWith("%") ? "%" : ""),
                        d.canonical_unit === "%" ? label(d.indicator) : d.canonical_unit,
                      ],
                      ["Reference period", period(r.period_start, d.frequency, fiscal(d)), freq[d.frequency]],
                      [
                        "Data status",
                        <Status value={r.record_class} />,
                        data.context.freshness.replaceAll("_", " "),
                      ],
                      [
                        "Available by",
                        period(r.available_at),
                        r.availability_basis === "local_first_seen"
                          ? "First received by Meridian"
                          : r.availability_basis.replaceAll("_", " "),
                      ],
                    ]}
                  />
                )}
                {data.rows.length ? (
                  <Chart
                    title={label(d.indicator)}
                    story={
                      explainSeries(d.indicator) +
                      readingStory(
                        dates,
                        grid.values.slice(-dates.length),
                        d.frequency,
                        d.canonical_unit,
                        fiscal(d),
                      )
                    }
                    dates={dates}
                    freq={d.frequency}
                    fiscal={fiscal(d)}
                    unit={d.canonical_unit}
                    height={350}
                    zoom
                    traces={[
                      {
                        name: label(d.indicator),
                        values: grid.values.slice(-dates.length),
                        style: r?.status === "estimate" ? "estimate" : "observed",
                        fill: true,
                      },
                    ]}
                  />
                ) : (
                  <Empty
                    title="No eligible history"
                    text="Try a later cutoff or choose an archived ALFRED series."
                  />
                )}
                <div className="chartfoot">
                  <span>
                    {d.period_convention} · {d.seasonal_adjustment} · {d.price_basis} · Base{" "}
                    {d.base_year || "n/a"}
                  </span>
                  <Methods />
                </div>
              </Section>
              <div className="split">
                <Section title="Observation history" sub={d.canonical_unit}>
                  <Table
                    caption="Observation history"
                    headers={["Period", "Value", "Class", "Release or vintage"]}
                    rows={data.rows
                      .filter((x) => dates.includes(x.period_start))
                      .reverse()
                      .map((x) => [
                        x.period_label_native || period(x.period_start, d.frequency),
                        fmt(x.value, 4),
                        x.is_partial ? "Partial" : x.record_class,
                        x.source_release_id || "—",
                      ])}
                  />
                </Section>
                <Section title="Series definition">
                  <div className="prose">
                    <p>
                      {d.provider_dataset} · {d.unit_native}
                    </p>
                    <p>
                      {d.transformation.replaceAll("_", " ")} · {d.transformation_version}
                    </p>
                    <p>
                      {data.context.warnings
                        .join(" ")
                        .replace(
                          "Latest revisions known only from local receipt.",
                          "Meridian can verify revisions only from the day it received them.",
                        )}
                    </p>
                    <p>{d.permitted_use.replace(/\bLocal research\b/gi, "Research use only")}</p>
                  </div>
                </Section>
              </div>
            </>
          )}
        </Wait>
      </Wait>
      <Outlook country={c} asOf={asOf} />
    </>
  )
}
export function Compare() {
  const { country } = useWork()
  const selected = [country, country === "USA" ? "IND" : "USA"]
  const [indicator, change] = useState("real_gdp_growth"),
    [range, setRange] = useState("10Y")
  const src = indicator.startsWith("general_gov") ? "imf" : "wdi"
  const q = useQuery(indicator + selected.join(""), (s) =>
    Promise.all(selected.map((c) => series(src + "." + c + "." + indicator, s))),
  )
  const panels: Record<string, S["Series"][]> = {}
  for (const item of q.data || []) {
    const k = item.context.definition.comparability_key
    ;(panels[k] ??= []).push(item)
  }
  return (
    <>
      <Header title="Compare economies">
        <Select label="Comparison indicator" options={annual} value={indicator} onChange={change} />
      </Header>
      <div className="comparison-pair">
        {selected.map((c) => (
          <span key={c}>
            <Flag country={c} />
            {economies[c]}
          </span>
        ))}
      </div>
      <Note>
        {src === "wdi"
          ? "World Bank annual reporting labels. National calendars may differ. No ranking."
          : "IMF WEO historical values. Estimates and projections excluded. Fiscal and calendar years stay separate."}{" "}
        {indicator === "real_gdp_per_capita" ? "Constant 2015 USD per person, non-PPP." : ""}
      </Note>
      <Wait q={q}>
        {Object.entries(panels).map(([id, ss]) => {
          const d = ss[0].context.definition
          const ds = ss.flatMap((x) => x.rows.map((y) => y.period_start)).sort()
          if (!ds.length) return <Empty key={id} />
          const dates = lastDates(axisDates(ds[0], ds.at(-1)!, "A"), range)
          const traces = ss.map((s) => {
            const def = s.context.definition
            const m = new Map(s.rows.map((r) => [r.period_start, val(r)]))
            return {
              name: economies[def.country_iso3],
              color: palette[selected.indexOf(def.country_iso3)],
              values: dates.map((t) => m.get(t) ?? null),
              style: s.rows.some((r) => r.record_class === "estimate")
                ? ("estimate" as const)
                : ("observed" as const),
            }
          })
          return (
            <Section
              key={id}
              title={annual[indicator]}
              sub={
                sources[d.source] +
                " · " +
                d.period_convention +
                " · " +
                d.canonical_unit +
                (d.base_year ? " · " + d.price_basis + " " + d.base_year : "")
              }
              actions={
                <Seg
                  label="Comparison range"
                  value={range}
                  onChange={setRange}
                  options={["5Y", "10Y", "All"]}
                />
              }
            >
              <Chart
                title={annual[indicator]}
                story={
                  explainSeries(indicator, ss.length > 1) +
                  (ss.length > 1
                    ? " Where the lines pull apart, the two economies are moving at different levels. The same year label can cover different reporting months."
                    : " This economy is shown separately because the reporting periods differ.")
                }
                dates={dates}
                freq="A"
                unit={d.canonical_unit}
                traces={traces}
                fiscal={fiscal(d)}
                zoom
              />
              <div className="caption">
                {ss.length} economies ·{" "}
                {ss
                  .filter((x) => x.context.freshness === "stale")
                  .map((x) => x.context.definition.country_iso3)
                  .join(", ") || "None"}{" "}
                stale ·{" "}
                {traces.some((t) => t.style === "estimate") ? "Dotted lines show provider estimates. " : ""}
                Shading indicates relative values within a year. Gaps are missing observations.
              </div>
              <Table
                caption="Aligned country comparison"
                headers={["Period", ...traces.map((t) => t.name), "Available"]}
                rows={dates
                  .map((t, i) => {
                    const v = traces.map((t) => t.values[i])
                    return [
                      period(t, "A", fiscal(d)),
                      ...v.map((x) => <Heat sample={v} v={x} />),
                      v.filter((x) => x != null).length,
                    ]
                  })
                  .reverse()}
              />
            </Section>
          )
        })}
      </Wait>
    </>
  )
}
