"use client"
import { useState, useRef, useEffect } from "react"
import { ExternalLink, Play, RefreshCw } from "lucide-react"
import { all, api, errorText, request, series, simulate, S } from "@/lib/api"
import {
  fiscal,
  freq,
  period,
  stamp,
  fmt,
  num,
  pct,
  pp,
  palette,
  seriesGrid,
  metrics,
  sources,
  title,
  label,
  quarterEnd,
  shift,
  category,
} from "@/lib/format"
import { priceStory, pathStory, regimeStory } from "@/lib/stories"
import { Story, Chart } from "@/lib/chart"
import {
  Wait,
  Section,
  Header,
  Country,
  Select,
  Status,
  Stats,
  Note,
  Table,
  Empty,
  ModeNotice,
  Methods,
  useWork,
  useQuery,
  Seg,
} from "@/lib/ui"
import { Revisions } from "./economies"

export function Inflation() {
  const { country: c, health } = useWork()
  const us = c === "USA"
  const [date, setDate] = useState("")
  const [span, setSpan] = useState("3Y")
  const q = useQuery("inf" + c + date, (s) =>
    api("inflation/decomposition", { country: c, period: date || undefined }, s),
  )
  const m = q.data?.data,
    r = m?.reconciliation
  const [code, setCode] = useState("")
  const selected = m?.components.find((i) => i.code === code) || m?.components[0]
  const approved = r?.status === "official_effects_reconciled" && q.data?.status === "ready"
  const monthly = useQuery(c !== "USA" ? "cpi-monthly-" + c : null, (s) =>
    request("inflation/history", { country: c }, s),
  )
  const headline = useQuery(c === "IND" ? "india-headline-history" : null, (s) => series(metrics.IND[1], s))
  const trend = useQuery(us ? "inflation-history" : null, (s) =>
    Promise.all(
      [metrics.USA[1], "fred.USA.cpi_food.yoy", "fred.USA.cpi_energy.yoy"].map((id) => series(id, s)),
    ),
  )
  const items = us
    ? Array.from({ length: 24 }, (_, i) => shift(health!.review_day, -24 + i))
    : ["2026-01-01", "2026-11-01"]
  const india = useQuery(c === "IND" ? "ind-statement" : null, (s) =>
    Promise.all(
      [...items].sort().map((period) => request("inflation/decomposition", { country: c, period }, s)),
    ),
  )
  const sliced = trend.data?.map((s) => seriesGrid(s))
  const releases = new Map(india.data?.map((x) => [x.period, x]))
  const indiaHeadline = headline.data && seriesGrid(headline.data)
  const indiaDates = indiaHeadline?.dates.filter((d) => !m || d <= m.period).slice(-parseInt(span) * 12) || []
  const division = monthly.data?.find((x) => x.code === selected?.code)
  const divisionRates = new Map(division?.points.map((x) => [x.period, num(x.value)]))
  const dates =
    sliced?.[0].dates.filter((d) => d <= (m?.period || health!.review_day)).slice(-parseInt(span) * 12) || []
  return (
    <>
      <Header title="Inflation Lab">
        <Country />
        <Select
          label="CPI period"
          options={{
            "": "Latest",
            ...Object.fromEntries(items.reverse().map((k) => [k, period(k, "M")])),
          }}
          value={date}
          onChange={setDate}
        />
      </Header>
      <Wait q={q}>
        {!m || !r || !selected ? (
          <Empty title="No reviewed release for this period" />
        ) : (
          <>
            <Section
              title={m.basket.definition + " · " + m.basket.scope}
              sub={
                m.attribution +
                " · " +
                (m.basket.adjustment === "unknown" ? "Adjustment unconfirmed" : m.basket.adjustment) +
                " · Base " +
                m.basket.base
              }
              actions={<Methods />}
            >
              <Stats
                items={[
                  ["Headline YoY", pct(m.headline.yoy), period(m.period, "M")],
                  ["Headline MoM", pct(m.headline.mom), "Same index basis"],
                  ["Index level", fmt(m.headline.level, 3), m.release_status],
                  [
                    "Residual",
                    r.residual_pp == null ? "Unavailable" : pp(r.residual_pp, 6),
                    approved ? "Limit " + fmt(r.threshold_pp, 3) + " pp" : "No reconciled effects",
                  ],
                ]}
              />
              {us ? (
                <Wait q={trend}>
                  {sliced && (
                    <>
                      <Chart
                        title="CPI component inflation"
                        story={priceStory(num(m.headline.yoy))}
                        dates={dates}
                        freq="M"
                        unit="%"
                        height={258}
                        traces={sliced.map((g, i) => ({
                          name: ["Headline YoY", "Food YoY", "Energy YoY"][i],
                          values: dates.map((t) => g.values[g.dates.indexOf(t)] ?? null),
                        }))}
                      />
                      <div className="chartfoot">
                        BLS via FRED · Monthly, NSA
                        <Seg label="CPI range" options={["1Y", "3Y", "5Y"]} value={span} onChange={setSpan} />
                      </div>
                      {dates.some((d) => ["2025-10-01", "2026-10-01"].includes(d)) && (
                        <p className="caption">
                          BLS did not collect October 2025 CPI. That month and the October 2026 YoY comparison
                          remain blank.{" "}
                          <a
                            className="textlink"
                            href="https://www.bls.gov/cpi/notices/2026/12m-changes-202610.htm"
                            target="_blank"
                            rel="noreferrer"
                          >
                            BLS notice <ExternalLink />
                          </a>
                        </p>
                      )}
                    </>
                  )}
                </Wait>
              ) : (
                <Wait q={headline}>
                  {indiaHeadline && (
                    <>
                      <Chart
                        title="India monthly CPI history"
                        story={priceStory(num(m.headline.yoy))}
                        dates={indiaDates}
                        freq="M"
                        traces={[
                          {
                            name: "Headline YoY",
                            values: indiaDates.map(
                              (t) => indiaHeadline.values[indiaHeadline.dates.indexOf(t)] ?? null,
                            ),
                          },
                          {
                            name: selected.name,
                            values: indiaDates.map((t) =>
                              division
                                ? (divisionRates.get(t) ?? null)
                                : num(releases.get(t)?.components.find((v) => v.code === selected.code)?.yoy),
                            ),
                            style: division ? "observed" : "point",
                          },
                        ]}
                        unit="%"
                        height={240}
                      />
                      <div className="chartfoot">
                        MoSPI · Monthly headline linked series.{" "}
                        {division
                          ? "Published division rates from " + period(division.points[0].period, "M") + "."
                          : "Selected division shows only reviewed release months."}
                        <Seg label="CPI range" options={["1Y", "3Y", "5Y"]} value={span} onChange={setSpan} />
                      </div>
                      {division?.conflicts.map((conflict) => (
                        <Note key={conflict.period} warn>
                          {period(conflict.period, "M")} is excluded from the division trend. The MoSPI API
                          reports {pct(conflict.value)} and the release table reports{" "}
                          {pct(conflict.release_value)}.
                        </Note>
                      ))}
                    </>
                  )}
                </Wait>
              )}
            </Section>
            <div className="split">
              <Section title={approved ? "Annual contributions" : "Component inflation"} sub={m.methodology}>
                {approved ? (
                  <Chart
                    title="BLS effects on annual CPI"
                    story="Each bar shows how much one group added to the annual inflation rate. A bar below zero means that group pulled inflation down. A large category can have a big effect even if its own prices moved only a little."
                    freq="label"
                    dates={m.components.map((x) => (x.code === "SA0L1E" ? "Core" : x.name))}
                    traces={[
                      {
                        name: "Annual effect",
                        values: m.components.map((x) => num(x.contribution_pp)),
                        style: "bar",
                      },
                    ]}
                    unit="pp"
                    height={200}
                  />
                ) : (
                  <Note warn>
                    Contributions unavailable.{" "}
                    {us
                      ? "A complete matched 12-month effects release is required."
                      : "Published division rates are descriptive only. Prior-year division levels and full-interval weights are unverified."}
                  </Note>
                )}
                <Table
                  caption="CPI components"
                  headers={["Category", "YoY", "MoM", "Weight", "Effect"]}
                  rows={m.components.map((x) => [
                    <button className="textlink" onClick={() => setCode(x.code)}>
                      {x.name}
                    </button>,
                    pct(x.yoy),
                    pct(x.mom),
                    pct(x.weight?.percent, 3),
                    approved ? pp(x.contribution_pp, 3) : "—",
                  ])}
                />
              </Section>
              <Section title="Category detail" sub={m.weight_vintage || "No reviewed weights"}>
                <Select
                  label="CPI component"
                  value={selected.code}
                  options={Object.fromEntries(m.components.map((x) => [x.code, x.name]))}
                  onChange={setCode}
                />
                <div className="prose">
                  <h3>
                    {selected.name} · {pct(selected.yoy)}
                  </h3>
                  <p>
                    {selected.weight
                      ? "Reference weight " +
                        pct(selected.weight.percent, 3) +
                        " for " +
                        period(selected.weight.valid_from, "M")
                      : "No dated reference weight"}
                    . {us ? "Relative importance is separate from annual effects." : "Reference month only."}
                  </p>
                  <p>
                    Monthly change in YoY · {pp(selected.yoy_change_pp)}
                    <br />
                    Base effect · {pp(selected.base_effect_pp)}
                    <br />
                    Current movement · {pp(selected.current_move_pp)}
                  </p>
                  <p>
                    Reviewed groups · {r.category_count}/{r.expected_count}
                    <br />
                    Reference total · {pct(r.coverage_percent, 3)}
                  </p>
                  {m.release_url && (
                    <a className="textlink" href={m.release_url} target="_blank" rel="noreferrer">
                      Official statement <ExternalLink />
                    </a>
                  )}
                </div>
              </Section>
            </div>
            <BuyingPower country={c} end={m.period} />
          </>
        )}
      </Wait>
    </>
  )
}
const colors: Record<string, string> = {
  inflationary_expansion: palette[2],
  inflationary_slowdown: palette[1],
  disinflationary_expansion: palette[0],
  disinflationary_slowdown: palette[3],
  near_threshold: "var(--muted)",
}
function Quadrant({ data }: { data: S["Result"] }) {
  const points = data.history.filter((r) => r.rule)
  const [picked, pick] = useState(points.length - 1)
  const x = Math.max(...points.map((p) => Math.abs(p.growth_change!))),
    y = Math.max(...points.map((p) => Math.abs(p.inflation_change!)))
  return (
    <div className="quarter-plot">
      <div className="quadrant" role="group" aria-label="Growth and inflation changes in percentage points">
        {[
          "inflationary_slowdown",
          "inflationary_expansion",
          "disinflationary_slowdown",
          "disinflationary_expansion",
        ].map((v) => (
          <span key={v} style={{ color: colors[v] }}>
            {title(v)}
          </span>
        ))}
        {points.map((p, i) => (
          <button
            key={p.start}
            className={i === picked ? "dot chosen" : "dot"}
            style={{
              left: 50 + (p.growth_change! * 46) / x + "%",
              top: 50 - (p.inflation_change! * 34) / y + "%",
              background: colors[p.rule!],
            }}
            title={period(p.start, "Q") + " · " + title(p.rule!)}
            aria-label={period(p.start, "Q")}
            tabIndex={i === picked ? 0 : -1}
            onClick={() => pick(i)}
          />
        ))}
      </div>
      <div className="chartfoot">
        <span>X · GDP ±{fmt(x / 0.92)} pp</span>
        <span>Y · CPI ±{fmt(y / 0.68)} pp</span>
      </div>
      <Story>
        Each dot is a quarter. Moving right means the economy was picking up speed. Moving up means prices
        were rising faster. Choose a quarter to see whether the two moved together or in opposite directions.
      </Story>
      <div className="toolbar mt-4">
        <Select
          label="Inspect quarterly state"
          options={Object.fromEntries(points.map((p, i) => [i, period(p.start, "Q")]))}
          value={String(picked)}
          onChange={(v) => pick(+v)}
        />
        <span>{title(points[picked].rule!)}</span>
      </div>
      <div className="caption">
        GDP {pp(points[picked].growth_change)} · CPI {pp(points[picked].inflation_change)}
      </div>
    </div>
  )
}
export function Regimes() {
  const { country: c } = useWork()
  const [target, set] = useState(c === "IND" ? "ind_cpi" : "usa_gdp")
  const q = useQuery(c === "USA" ? "regime" : null, (s) => request("regimes", {}, s))
  const b = useQuery("break" + target, async (s) => {
    const study = await request("breaks", { target }, s)
    const readings = await series(study.provenance.sources[0].series_id, s)
    const eligible = study.segments.filter((g) => g.used)
    const filtered = readings.rows.filter((r) =>
      eligible.some((g) => g.span.first <= r.period_start && g.span.last >= r.period_start),
    )
    return { study, grid: seriesGrid({ ...readings, rows: filtered }) }
  })
  const d = q.data,
    current = d?.current,
    breaks = b.data?.study.segments.flatMap((x) => x.candidates).filter((x) => x.primary) || []
  const countryOnly = c === "USA"
  return (
    <>
      <Header title="Regime analysis">
        <Country />
      </Header>
      {!countryOnly ? (
        <Note>
          India has enough price history to check for shifts in inflation below. Its 14 paired quarters of
          growth and inflation are too few to classify economic regimes.
        </Note>
      ) : (
        <Wait q={q}>
          {d && current && (
            <>
              <div className="split regime-overview">
                <Section
                  title={title(current.rule || "Unclassified")}
                  sub={period(current.start, "Q") + " · Latest eligible quarter"}
                >
                  <Stats
                    items={[
                      ["Real GDP YoY", pct(current.gdp), pp(current.growth_change) + " momentum"],
                      ["Quarter-end CPI", pct(current.cpi), pp(current.inflation_change) + " momentum"],
                    ]}
                  />
                  <div className="strip">
                    {d.history.map((x) => (
                      <i
                        key={x.start}
                        title={period(x.start, "Q") + " · " + (x.rule ? title(x.rule) : "Warm-up")}
                        style={{ background: colors[x.rule || ""] }}
                      />
                    ))}
                  </div>
                  <div className="chartfoot">
                    <span>{period(d.history[0].start, "Q")}</span>
                    <span>{period(current.start, "Q")}</span>
                  </div>
                  <div className="legend mt-4">
                    {Object.keys(colors).map((k) => (
                      <span key={k}>
                        <i style={{ color: colors[k] }} />
                        {title(k)}
                      </span>
                    ))}
                  </div>
                  <Story>{regimeStory(current.growth_change!, current.inflation_change!)}</Story>
                  <Transitions data={d} />
                  <div className="caption">
                    BEA and BLS via FRED · Quarterly · Historical labels only. These do not identify official
                    recessions.
                  </div>
                </Section>
                <Section title="Growth and inflation" sub="Select a point or use the quarter list">
                  <Quadrant data={d} />
                </Section>
              </div>
              <div className="regime-tables">
                <details className="panel">
                  <summary>Historical regime intervals</summary>
                  <Intervals data={d} />
                </details>
                <details className="panel">
                  <summary>Mixture diagnostics</summary>
                  <p className="method-copy">
                    This checks whether groups of similar quarters hold up in the data. A lower BIC suggests a
                    closer fit after accounting for complexity. A group with too few quarters can be
                    unreliable even when the fit looks good.
                  </p>
                  <Table
                    caption="Mixture diagnostic"
                    headers={["Clusters", "BIC", "Min. prevalence", "Supported"]}
                    rows={d.candidates.map((x) => [
                      x.k,
                      fmt(x.bic),
                      pct(x.min_share * 100, 1),
                      x.supported ? "Yes" : "No",
                    ])}
                  />
                </details>
                <details className="panel">
                  <summary>How to interpret these labels</summary>
                  <p className="method-copy">
                    We compare two-quarter averages of output growth and inflation. The latest revised figures
                    are used throughout. A change close to zero falls near the threshold, so small revisions
                    may change the label.
                  </p>
                  <p className="caption">{d.warnings.join(" ")}</p>
                </details>
              </div>
            </>
          )}
        </Wait>
      )}
      <Section
        title="Structural breaks"
        sub="Retrospective PELT · dashed lines mark candidate boundaries"
        actions={
          countryOnly ? (
            <Select
              label="Break target"
              value={target}
              options={{ usa_gdp: "Real GDP", usa_cpi: "CPI inflation" }}
              onChange={set}
            />
          ) : undefined
        }
      >
        <Wait q={b}>
          {b.data && (
            <>
              <Chart
                title="Change points"
                story={
                  "This tracks " +
                  (target === "usa_gdp" ? "growth in output" : "consumer price changes") +
                  " compared with a year earlier. " +
                  (breaks.length
                    ? "The dashed lines mark places where the usual level or the size of swings may have changed. The test uses later data too, so these dates were only visible in hindsight."
                    : "The test found no lasting shift at this setting. Short spikes can still appear without changing the longer-term pattern.")
                }
                dates={b.data.grid.dates}
                freq={b.data.study.provenance.sources[0].frequency}
                unit="%"
                traces={[
                  {
                    name:
                      target === "usa_gdp"
                        ? "US real GDP YoY"
                        : target === "ind_cpi"
                          ? "India CPI YoY"
                          : "US CPI YoY",
                    values: b.data.grid.values,
                  },
                ]}
                marks={breaks.map((x) => x.period)}
                zoom
              />
              <p className="caption">
                {b.data.study.provenance.sources[0].attribution} · {b.data.study.detector} · Minimum{" "}
                {b.data.study.min_segment} periods.{" "}
                {b.data.study.methodology &&
                  "The January 2025 basket change is excluded from statistical segmentation."}{" "}
                Boundaries use data on both sides.
              </p>
              <Table
                caption="Primary segment changes"
                headers={["Boundary", "Measure", "Before", "After", "Penalty", "Sensitivity"]}
                left={2}
                rows={breaks.map((x) => [
                  period(x.period, target === "usa_gdp" ? "Q" : "M"),
                  x.channel === "mean" ? "Mean YoY %" : "Mean absolute step · pp",
                  fmt(x.channel === "mean" ? x.before.mean_yoy : x.before.mean_absolute_step),
                  fmt(x.channel === "mean" ? x.after.mean_yoy : x.after.mean_absolute_step),
                  fmt(x.penalty),
                  x.sensitivity,
                ])}
              />
            </>
          )}
        </Wait>
      </Section>
    </>
  )
}

export function Scenarios() {
  const { country, health, rememberScenario } = useWork()
  const [variable, choose] = useState("funds"),
    [kind, setKind] = useState("impulse"),
    [horizon, setH] = useState(4),
    [start, setStart] = useState(0),
    [values, write] = useState(["0.50", "0.50", "0.50", "0.50"])
  const [result, save] = useState<S["Simulation"]>(),
    [warnings, notes] = useState<string[]>([]),
    [error, fail] = useState(""),
    [busy, pending] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const q = useQuery(country === "USA" ? "bounds" : null, (s) => request("scenarios", {}, s))
  const limit = q.data?.[variable]
  const dates = Array.from({ length: horizon }, (_, i) => quarterEnd(health!.review_day, i))
  const n = kind === "path" ? horizon - start : 1
  const shock = values.slice(0, n).map(num)
  const invalid = !limit || shock.some((x) => x === null || x < limit.low_pp || x > limit.high_pp)
  async function run() {
    if (invalid || busy) return
    const ctrl = new AbortController()
    controller.current = ctrl
    pending(true)
    fail("")
    try {
      const reply = await simulate(
        {
          name: "workspace",
          economy: "USA",
          kind: kind as S["Spec"]["kind"],
          variable: variable as S["Spec"]["variable"],
          unit: "pp",
          implementation: dates[start],
          horizon,
          values: shock as number[],
        },
        ctrl.signal,
      )
      if (!reply.data) throw new Error(reply.warnings.join(" ") || "Scenario unavailable.")
      rememberScenario?.(reply.data.spec)
      save(reply.data)
      notes(reply.warnings)
    } catch (e) {
      if (!ctrl.signal.aborted) fail(errorText(e))
    } finally {
      pending(false)
    }
  }
  const steps = result?.steps || []
  return (
    <>
      <Header title="Scenario Studio">
        <Country scope={["USA"]} />
      </Header>
      {country !== "USA" ? (
        <ModeNotice country={country} module="Simulation" />
      ) : (
        <>
          <Note warn>
            Conditional research only. Associations can change sign. These paths do not identify policy
            effects or give investment advice.
          </Note>
          <div className="scenario-layout">
            <Section title="Shock settings" sub="US quarterly real GDP growth">
              <Wait q={q}>
                {limit && (
                  <form
                    className="settings"
                    onSubmit={(e) => {
                      e.preventDefault()
                      run()
                    }}
                    onChange={() => {
                      save(undefined)
                      fail("")
                    }}
                  >
                    <fieldset disabled={busy}>
                      <label>Exposure</label>
                      <Select
                        label="Exposure"
                        value={variable}
                        options={{
                          funds: "Effective federal funds rate",
                          payroll: "Payroll growth YoY",
                        }}
                        onChange={choose}
                      />
                      <label>Shock type</label>
                      <Select
                        label="Shock type"
                        options={{
                          impulse: "One-quarter impulse",
                          sustained: "Sustained",
                          path: "Custom path",
                        }}
                        value={kind}
                        onChange={setKind}
                      />
                      <label>GDP horizon</label>
                      <Seg
                        label="GDP horizon"
                        options={["1Q", "2Q", "3Q", "4Q"]}
                        value={horizon + "Q"}
                        onChange={(x) => {
                          setH(parseInt(x))
                          setStart(0)
                          save(undefined)
                        }}
                      />
                      <label>Implementation date</label>
                      <Select
                        label="Implementation date"
                        options={Object.fromEntries(dates.map((d, i) => [i, period(d)]))}
                        value={String(start)}
                        onChange={(x) => setStart(+x)}
                      />
                      {shock.map((_, i) => (
                        <label key={i}>
                          {kind === "path" ? period(dates[i + start], "M") : "Deviation"} · percentage points
                          <input
                            type="number"
                            step="any"
                            min={limit.low_pp}
                            max={limit.high_pp}
                            value={values[i]}
                            required
                            onChange={(e) =>
                              write((prev) => prev.map((x, j) => (j === i ? e.target.value : x)))
                            }
                          />
                        </label>
                      ))}
                      <p role="status" className={invalid ? "amber caption" : "caption"}>
                        {invalid ? "Enter a valid deviation. " : ""}Range{" "}
                        {fmt(Math.ceil(limit.low_pp * 10000) / 10000, 4)} to{" "}
                        {fmt(Math.floor(limit.high_pp * 10000) / 10000, 4)} pp. One exposure at a time.
                      </p>
                      <button type="submit" className="primary" disabled={invalid || busy}>
                        <Play />
                        {busy ? "Simulating…" : "Run scenario"}
                      </button>
                    </fieldset>
                  </form>
                )}
              </Wait>
            </Section>
            <Section title="Conditional paths" sub="Baseline and changed GDP growth · YoY">
              {error && <Note warn>{error}</Note>}
              {busy ? (
                <div role="status" className="skeleton">
                  <i />
                  <i />
                  <i />
                </div>
              ) : result ? (
                <>
                  <Chart
                    title="Conditional GDP paths"
                    story={pathStory(steps[steps.length - 1].delta_pp.point)}
                    dates={steps.map((x) => x.quarter)}
                    freq="Q"
                    unit="%"
                    traces={[
                      {
                        name: "Flat baseline",
                        values: steps.map((x) => x.baseline.point),
                      },
                      {
                        name: "Scenario",
                        style: "forecast",
                        values: steps.map((x) => x.scenario.point),
                      },
                    ]}
                  />
                  <Table
                    caption="Simulated trajectories"
                    headers={["Target", "Baseline", "Scenario", "Δ pp", "80% Δ", "95% Δ"]}
                    rows={steps.map((x) => [
                      period(x.quarter, "Q"),
                      pct(x.baseline.point, 4),
                      pct(x.scenario.point, 4),
                      pp(x.delta_pp.point, 4),
                      fmt(x.delta_pp.lower80, 3) + " to " + fmt(x.delta_pp.upper80, 3),
                      fmt(x.delta_pp.lower95, 3) + " to " + fmt(x.delta_pp.upper95, 3),
                    ])}
                  />
                  <Table
                    caption="Path uncertainty"
                    headers={["Target", "Path", "80% range", "95% range"]}
                    rows={steps.flatMap((x) =>
                      (["baseline", "scenario"] as const).map((k) => [
                        period(x.quarter, "Q"),
                        title(k),
                        fmt(x[k].lower80) + " to " + pct(x[k].upper80),
                        fmt(x[k].lower95) + " to " + pct(x[k].upper95),
                      ]),
                    )}
                  />
                  <div className="caption">
                    {period(result.cutoff)} · {result.assumptions.join(" ")}
                  </div>
                </>
              ) : (
                <Empty
                  title="Set a path to compare"
                  text="Choose a deviation from the most recent exposure. Zero reproduces the baseline. Implementation uses the final monthly reading of the selected quarter."
                />
              )}
            </Section>
          </div>
          {result && (
            <details className="method-fold">
              <summary>Scenario assumptions and limits</summary>
              <p>{warnings.join(" ")}</p>
            </details>
          )}
        </>
      )}
    </>
  )
}
export function Observatory() {
  const w = useWork(),
    h = w.health!
  const [filter, setFilter] = useState("all"),
    [term, search] = useState("")
  const q = useQuery("observatory", async (s) => {
    const [sources, cat, quality, runs] = await Promise.all([
      request("sources", {}, s),
      all("series", {}, s),
      all("quality", {}, s),
      request("runs", { kind: "refresh" }, s),
    ])
    return { sources, cat, quality, runs }
  })
  const data = q.data
  const selected = data?.cat.filter(
    (x) =>
      (filter === "all" || x.definition.source === filter) &&
      [x.definition.series_id, category(x.definition), x.definition.provider_series_id]
        .join(" ")
        .toLowerCase()
        .includes(term.toLowerCase()),
  )
  return (
    <>
      <Header title="Data Observatory">
        <button className="control" onClick={w.retry}>
          <RefreshCw /> Reload snapshot
        </button>
      </Header>
      <Wait q={q}>
        {data && (
          <>
            <Section title="Data coverage" sub={"Last refresh check · " + stamp(h.last_refresh)}>
              <Stats
                items={[
                  ["Snapshot", period(h.review_day)],
                  ["Series", data.cat.length],
                  ["Stale series", data.cat.filter((c) => c.freshness === "stale").length],
                  ["Latest collection", period(h.last_collection)],
                ]}
              />
              <Note warn={h.degraded.length > 0}>
                {h.unavailable.join(" ")} A successful refresh check can leave old observations in place.
                Manual sources require a verified import. No automatic live feed.
              </Note>
              <Table
                caption="Source coverage"
                headers={["Provider", "Mode", "Last check", "Result", "Series", "Stale", "Failed", "Health"]}
                left={2}
                rows={data.sources.map((r) => [
                  <button className="textlink" onClick={() => setFilter(r.provider)}>
                    {sources[r.provider]}
                  </button>,
                  title(r.mode),
                  period(r.last_check),
                  r.refresh_result,
                  r.series,
                  r.stale,
                  r.failed,
                  <Status value={r.status} />,
                ])}
              />
            </Section>
            <Section
              title="Coverage and quality"
              sub={selected?.length + " definitions · archived metadata"}
              actions={
                <>
                  <input
                    aria-label="Filter series"
                    type="search"
                    placeholder="Find a series"
                    value={term}
                    onChange={(e) => search(e.target.value)}
                  />
                  <Select
                    label="Provider"
                    options={{ all: "All providers", ...sources }}
                    value={filter}
                    onChange={setFilter}
                  />
                </>
              }
            >
              <Table
                caption="Coverage and QA"
                headers={[
                  "Series",
                  "Country",
                  "Source",
                  "Cadence",
                  "Stale after",
                  "Latest period",
                  "Valid",
                  "Null",
                  "Gaps",
                  "Partial",
                  "Quarantined",
                  "Freshness",
                ]}
                left={3}
                rows={
                  selected?.map((r) => {
                    const d = r.definition,
                      a = data.quality.find((x) => x.series_id === d.series_id)
                    return [
                      <button
                        className="textlink"
                        onClick={() => w.go("explorer", d.country_iso3, d.series_id)}
                      >
                        {label(d.indicator)}
                      </button>,
                      d.country_iso3,
                      <a href={d.source_url} rel="noreferrer" target="_blank" className="textlink">
                        {sources[d.source]} <ExternalLink />
                      </a>,
                      freq[d.frequency],
                      d.stale_after_days == null ? "No threshold" : d.stale_after_days + " days",
                      period(r.end, d.frequency, fiscal(d)),
                      r.usable,
                      r.nulls,
                      a?.gaps,
                      r.partial,
                      a?.quarantine_count,
                      <Status value={r.freshness} />,
                    ]
                  }) || []
                }
              />
              <p className="caption">
                Gaps come from canonical quality checks. Supplement-only histories have separate coverage.
              </p>
            </Section>
            <div className="split">
              <Revisions />
              <Section title="Refresh history">
                <Table
                  caption="Refresh checks"
                  headers={["Completed", "Result", "Requests"]}
                  rows={data.runs.map((r) => [stamp(r.finished), <Status value={r.result} />, r.requests])}
                />
              </Section>
            </div>
            <Section title="Source limitations">
              <Table
                caption="Provider notes"
                headers={["Provider", "Usage and limitations"]}
                left={2}
                rows={data.sources.map((s) => [sources[s.provider], s.limitation])}
              />
            </Section>
          </>
        )}
      </Wait>
    </>
  )
}

function BuyingPower({ country, end }: { country: string; end: string }) {
  const [span, change] = useState("5Y")
  const q = useQuery("power" + country + end + span, (s) =>
    request("inflation/purchasing-power", { country, end, years: span[0] }, s),
  )
  const power = q.data
  const unit = country === "IND" ? "₹" : "$"
  const start = period(power?.months[0]?.period, "M")
  const last = power?.months.at(-1)?.buying_power
  return (
    <Section
      title={"What " + unit + "100 can buy"}
      sub="Purchasing power · Same amount of cash, changing prices"
      actions={
        <Seg value={span} onChange={change} options={["1Y", "3Y", "5Y"]} label="Purchasing power window" />
      }
    >
      <Wait q={q}>
        {power && (
          <>
            <Stats
              items={[
                ["Starting budget", unit + "100", start],
                [
                  "Same basket now",
                  power.basket_cost == null ? "—" : unit + fmt(power.basket_cost),
                  period(end, "M"),
                ],
                ["Buying power now", last == null ? "—" : unit + fmt(last), "In " + start + " prices"],
              ]}
            />
            <Chart
              title="Purchasing power"
              unit={power.currency}
              dates={power.months.map((x) => x.period)}
              freq="M"
              height={210}
              traces={[
                {
                  name: "Value of " + unit + "100 at " + start + " prices",
                  values: power.months.map((x) => x.buying_power),
                  fill: true,
                },
              ]}
              story={
                (last == null
                  ? "There’s no complete reading for the final month."
                  : "In " +
                    period(end, "M") +
                    ", " +
                    unit +
                    "100 bought what " +
                    unit +
                    fmt(last) +
                    " bought in " +
                    start +
                    ".") +
                " A falling line means the same money buys less. Even when inflation slows, the cost of a typical basket can keep climbing."
              }
            />
            <div className="caption">
              {power.attribution} ·{" "}
              {country === "IND" ? "Official linked headline index" : "US city average, unadjusted"} · A fixed
              cash budget excludes any change in income.
            </div>
          </>
        )}
      </Wait>
    </Section>
  )
}

function Intervals({ data }: { data: S["Result"] }) {
  const [index, go] = useState(0)
  const all = [...data.intervals].reverse()
  const pages = Math.ceil(all.length / 6)
  return (
    <>
      <Table
        caption="Regime runs"
        headers={["Regime", "From", "Through", "Quarters"]}
        rows={all
          .slice(index * 6, index * 6 + 6)
          .map((x) => [title(x.state), period(x.start, "Q"), period(x.end, "Q"), x.periods])}
      />
      {pages > 1 && (
        <div className="interval-pages">
          <span aria-live="polite">
            Page {index + 1} of {pages} · {all.length} intervals
          </span>
          <button className="control" disabled={!index} onClick={() => go(index - 1)}>
            Newer
          </button>
          <button className="control" disabled={index >= pages - 1} onClick={() => go(index + 1)}>
            Older
          </button>
        </div>
      )}
    </>
  )
}

function Transitions({ data }: { data: S["Result"] }) {
  const [state, set] = useState(data.current?.rule ?? "")
  const rows = data.transitions
    .filter((t) => t.path === "rule" && t.previous === state)
    .sort((a, b) => b.count - a.count)
  const total = rows.reduce((sum, x) => sum + x.count, 0)
  const same = rows.find((x) => x.following === state)?.count ?? 0
  return (
    <div className="followed">
      <div>
        <h3>What came next?</h3>
        <Select
          label="Starting pattern"
          value={state}
          onChange={set}
          options={Object.fromEntries(Object.keys(colors).map((k) => [k, title(k)]))}
        />
      </div>
      {total > 0 ? (
        <>
          <div role="list" aria-label="Following quarters">
            {rows.map((x) => (
              <div role="listitem" className="follow-row" key={x.following}>
                <span>{title(x.following)}</span>
                <i>
                  <b style={{ width: (100 * x.count) / total + "%", background: colors[x.following] }} />
                </i>
                <strong>{x.count}</strong>
              </div>
            ))}
          </div>
          <Story>{`The same pattern continued in ${same} of ${total} cases with a known next quarter. In the other ${total - same}, the next quarter had a different label. These counts describe the past and don’t predict the next quarter.`}</Story>
        </>
      ) : (
        <p>No following quarters are available.</p>
      )}
    </div>
  )
}
