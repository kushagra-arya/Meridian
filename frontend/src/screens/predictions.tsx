"use client"
import { useState } from "react"
import { api, all, request, series, S } from "@/lib/api"
import {
  period,
  stamp,
  fmt,
  pct,
  pp,
  share,
  title,
  targets,
  targetId,
  palette,
  axisDates,
  val,
  shift,
} from "@/lib/format"
import {
  Country,
  Empty,
  Header,
  LinkTo,
  Methods,
  ModeNotice,
  Note,
  Section,
  Seg,
  Select,
  Stats,
  Table,
  useModels,
  useQuery,
  useWork,
  Wait,
} from "@/lib/ui"
import { Chart } from "@/lib/chart"
type Model = S["Model"]
const range = (v?: number[] | null) => (v ? fmt(v[0]) + " to " + pct(v[1]) : "Withheld")
const bounds = (v?: number[] | null): [number, number] | null => (v && v.length === 2 ? [v[0], v[1]] : null)
function Summary({ model, models }: { model: Model; models: Model[] }) {
  const { go } = useWork()
  const comparison = models.find(
    (m) =>
      m.evaluation_id === model.evaluation_id &&
      m.stage === model.stage &&
      m.horizon === model.horizon &&
      m.family === "persistence",
  )
  return (
    <Section
      title="Evaluation"
      sub={title(model.basis) + " · test window"}
      actions={
        <button className="textlink" onClick={() => go("models", model.country, model.model_id)}>
          Model Lab ↗
        </button>
      }
    >
      <Stats
        items={[
          ["MAE", fmt(model.scores.mae, 3), "pp"],
          ["Persistence MAE", fmt(comparison?.scores.mae, 3), "pp"],
          ["RMSE", fmt(model.scores.rmse, 3), "pp"],
          ["vs persistence", share(model.scores.skill_vs_persistence), "MAE skill"],
          ["Test origins", model.scores.n],
        ]}
      />
      <p className="caption">
        {(model.scores.skill_vs_persistence ?? 0) < 0 ? "Persistence had lower test error. " : ""}
        {model.warnings.join(" ")}
      </p>
    </Section>
  )
}
export function Nowcasting() {
  const { country } = useWork()
  const [stage, setStage] = useState("M3")
  const [quarter, setQuarter] = useState("")
  const q = useQuery(country === "USA" ? "nowcasts" : null, async (s) => {
    const [issues, models, gdp] = await Promise.all([
      request("nowcasts", {}, s),
      request("models", { task: "nowcast" }, s),
      series("fred.USA.real_gdp.yoy", s),
    ])
    const runs = issues
      .flatMap((r) => ("quarter" in r.result ? [r.result] : []))
      .sort((a, b) => a.cutoff.localeCompare(b.cutoff))
    return { runs, models, gdp }
  })
  const quarters = [...new Set(q.data?.runs.map((r) => r.quarter))]
  const t = quarter || quarters.at(-1)
  const runs = q.data?.runs.filter((r) => r.quarter === t) || []
  const r = runs.find((x) => "M" + x.stage === stage) ?? runs.at(-1)
  const model = q.data?.models.find((x) => x.stage === r?.stage && x.role === "primary")
  const actual = q.data?.gdp.rows.find((x) => x.period_start === t)
  return (
    <>
      <Header title="GDP nowcasting">
        <Country scope={["USA"]} />
        {t && (
          <Select
            label="Target quarter"
            value={t}
            options={Object.fromEntries(quarters.map((x) => [x, period(x, "Q")]))}
            onChange={setQuarter}
          />
        )}
      </Header>
      {country !== "USA" ? (
        <ModeNotice country={country} module="GDP nowcast" />
      ) : (
        <Wait q={q}>
          {!r ? (
            <Empty title="No dated nowcast" />
          ) : (
            <>
              <Section
                title={period(t, "Q") + " · Real GDP growth"}
                sub={"US · BEA GDPC1 via ALFRED · " + r.model_version}
                actions={
                  <Seg
                    value={"M" + r.stage}
                    options={runs.map((v) => "M" + v.stage)}
                    label="Information month"
                    onChange={setStage}
                  />
                }
              >
                <Stats
                  items={[
                    ["Nowcast", pct(r.point), period(r.cutoff) + " cutoff"],
                    ...r.intervals.map(
                      (b) =>
                        [
                          b.nominal + "% range",
                          b.lower == null ? "Withheld" : fmt(b.lower) + " to " + pct(b.upper),
                          b.calibration_n + " prior errors",
                        ] as [string, string, string],
                    ),
                    [
                      "Official GDP",
                      actual ? pct(actual.value) : "Unreleased",
                      actual ? "Latest revision" : "No observed target",
                    ],
                  ]}
                />
                <Chart
                  title="Nowcast evolution"
                  story={
                    "Each point estimates growth for " +
                    period(t, "Q") +
                    " using the releases available on that date. Follow the points to see how the estimate changed as new information arrived. The shaded ranges show how uncertain it was before the official figure came out."
                  }
                  dates={runs.map((n) => n.cutoff)}
                  freq="D"
                  traces={[
                    {
                      name: "Ridge nowcast",
                      values: runs.map((x) => x.point),
                      style: "forecast",
                    },
                  ]}
                  unit="%"
                  height={240}
                  bands={[95, 80].map((n, j) => ({
                    name: n + "% interval",
                    color: j ? palette[0] : "var(--band-outer)",
                    bounds: runs.map((x) => {
                      const b = x.intervals.find((v) => v.nominal === n)
                      return b && b.lower != null && b.upper != null ? [b.lower, b.upper] : null
                    }),
                  }))}
                />
                <div className="chartfoot">
                  <span>Information dates · GDP YoY, %</span>
                  <Methods />
                </div>
              </Section>
              <Section
                title="Information available by vintage"
                sub="The payroll mask covers the three reference months in the target quarter."
              >
                <Table
                  caption="Vintage inputs"
                  headers={[
                    "Cutoff",
                    "GDP lag YoY",
                    "Payroll period",
                    "Payroll YoY",
                    "Month 1",
                    "Month 2",
                    "Month 3",
                    "Estimate",
                  ]}
                  rows={runs.map((n) => [
                    period(n.cutoff),
                    pct(n.features.gdp_yoy),
                    period(n.features.payroll_period, "M"),
                    pct(n.features.payroll_yoy),
                    ...n.features.payroll_mask.map((k) => (k ? "Available" : "—")),
                    pct(n.point),
                  ])}
                />
                <p className="caption">
                  Training through {period(r.training_end, "Q")} · {r.training_n} quarters ·{" "}
                  {r.warnings.join(" ")}
                </p>
              </Section>
              {model && <Summary model={model} models={q.data?.models || []} />}
            </>
          )}
        </Wait>
      )}
    </>
  )
}
export function Forecasts() {
  const { country, health } = useWork()
  const [selection, setSelection] = useState(country === "IND" ? "ind_cpi" : "usa_ip")
  const [h, setH] = useState("1M")
  const [span, setSpan] = useState("3Y")
  const q = useQuery(selection + span, async (s) => {
    const [readings, issues, models] = await Promise.all([
      series(targetId(selection), s, {
        start: shift(health!.review_day, -12 * parseInt(span) - 2),
      }),
      api("forecasts", { target: selection }, s),
      request("models", { target: selection, task: "monthly" }, s),
    ])
    const predictions =
      issues.data
        ?.flatMap((i) => ("forecast_id" in i.result ? [i.result] : []))
        .sort((a, b) => a.horizon - b.horizon) || []
    return {
      readings,
      predictions,
      models,
      warnings: issues.warnings,
      state: issues.status,
    }
  })
  const { predictions = [], readings, models = [] } = q.data || {}
  const chosen = predictions.find((p) => p.horizon === parseInt(h))
  const seriesName = targets[selection] + (selection === "usa_unemployment" ? " rate" : " YoY")
  const model = models.find((m) => m.role === "selected" && m.horizon === parseInt(h))
  const end = readings?.rows.at(-1)?.period_start
  const dates = end
    ? axisDates(shift(end, 1 - 12 * parseInt(span)), predictions.at(-1)?.target ?? end, "M")
    : []
  const map = new Map(readings?.rows.map((r) => [r.period_start, val(r)]))
  const future = new Map(predictions.map((p) => [p.target, p]))
  const options =
    country === "IND"
      ? { ind_cpi: "CPI inflation" }
      : Object.fromEntries(["usa_ip", "usa_unemployment", "usa_cpi"].map((k) => [k, targets[k]]))
  return (
    <>
      <Header title="Forecasts">
        <Country />
        <Select label="Forecast target" options={options} value={selection} onChange={setSelection} />
      </Header>
      <Wait q={q}>
        {readings && (
          <>
            {!chosen && (
              <Note warn>Forecast withheld. {q.data?.warnings.join(" ") || "No issued result."}</Note>
            )}
            {chosen && q.data?.state === "stale" && <Note warn>Showing the last available forecast.</Note>}
            <Section
              title={seriesName}
              sub={readings.context.definition.attribution + " · Monthly"}
              actions={
                <Seg value={h} onChange={setH} options={["1M", "3M", "6M"]} label="Forecast horizon" />
              }
            >
              {chosen && (
                <Stats
                  items={[
                    ["Target month", period(chosen.target, "M"), title(chosen.champion)],
                    ["MERIDIAN", pct(chosen.point), period(chosen.cutoff) + " cutoff"],
                    ["80% interval", range(chosen.range80)],
                    ["95% interval", range(chosen.range95)],
                  ]}
                />
              )}
              <Chart
                title={seriesName}
                story={
                  (selection === "usa_unemployment"
                    ? "The line tracks the share of the workforce without a job and looking for one."
                    : selection === "usa_ip"
                      ? "The line shows how much industrial output changed from a year earlier."
                      : "The line shows how fast consumer prices changed over a year.") +
                  (chosen
                    ? " For " +
                      period(chosen.target, "M") +
                      ", the model estimates " +
                      pct(chosen.point) +
                      ". The shaded ranges show how much the outcome could vary based on past errors."
                    : predictions.length
                      ? " The separate points are estimates for future months. Wider ranges mean there is more uncertainty."
                      : " Only past readings are shown. The model needs an uninterrupted run of recent observations before it can issue another forecast.")
                }
                dates={dates}
                freq="M"
                unit="%"
                traces={[
                  {
                    name: "Observed",
                    values: dates.map((t) => map.get(t) ?? null),
                    fill: true,
                  },
                  ...(predictions.length
                    ? [
                        {
                          name: "MERIDIAN forecast",
                          color: palette[1],
                          style: "point" as const,
                          values: dates.map((t) => future.get(t)?.point ?? null),
                        },
                      ]
                    : []),
                ]}
                bands={
                  predictions.length
                    ? [95, 80]
                        .map((n) => ({
                          name: n + "% interval",
                          color: palette[1],
                          bounds: dates.map((t) =>
                            bounds(n === 95 ? future.get(t)?.range95 : future.get(t)?.range80),
                          ),
                        }))
                        .filter((b) => b.bounds.some(Boolean))
                    : []
                }
              />
              <div className="chartfoot">
                <span>Only issued months have projections. Gaps remain empty.</span>
                <Seg options={["1Y", "3Y", "5Y"]} label="Observed history" value={span} onChange={setSpan} />
              </div>
              {chosen && (
                <>
                  <Table
                    caption="Issued projections"
                    headers={["Target", "Horizon", "Forecast", "80% interval", "95% interval", "Persistence"]}
                    rows={predictions.map((p) => [
                      period(p.target, "M"),
                      p.horizon + "M",
                      pct(p.point),
                      range(p.range80),
                      range(p.range95),
                      pct(p.persistence),
                    ])}
                  />
                  <p className="caption">
                    {chosen.model_version} · Training {period(chosen.training_start, "M")} –{" "}
                    {period(chosen.training_end, "M")} · Processed {stamp(chosen.timestamp)}.{" "}
                    {chosen.assumptions}
                  </p>
                </>
              )}
            </Section>
            {model && <Summary model={model} models={models} />}
          </>
        )}
      </Wait>
      <Note>
        IMF WEO projections use annual targets and cannot be overlaid on these monthly readings.{" "}
        <LinkTo page="explorer">View annual outlook</LinkTo>
      </Note>
    </>
  )
}
export function Lab() {
  const w = useWork()
  const catalog = useModels()
  const choices = catalog.data || []
  const [selected, choose] = useState(w.id || "")
  const model =
    choices.find((m) => m.model_id === selected) ||
    choices.find(
      (m) =>
        m.country === w.country &&
        m.role === "selected" &&
        m.horizon === 1 &&
        m.target === (w.country === "IND" ? "ind_cpi" : "usa_ip"),
    ) ||
    choices.find((m) => m.task === "nowcast" && m.role === "primary")
  const related = choices.filter((m) => m.task === model?.task && m.target === model?.target)
  const comparable = related.filter((m) => m.stage === model?.stage && m.horizon === model?.horizon)
  const [peer, setPeer] = useState("")
  const alternatives = comparable.filter((x) => x !== model)
  const baseline =
    alternatives.find((m) => m.model_id === peer) ||
    alternatives.find((m) => m.family === "persistence") ||
    alternatives[0]
  const q = useQuery(model && baseline ? model.model_id + baseline.model_id : null, async (s) => {
    const left = model!.model_id,
      right = baseline!.model_id
    const [match, x, y] = await Promise.all([
      request("backtests/compare", { left, right }, s),
      all("backtests", { model_id: left, split: "test" }, s),
      all("backtests", { model_id: right, split: "test" }, s),
    ])
    const records = (rows: S["Origin"][]) =>
      match.periods.map(([cut, period]) => rows.find((r) => r.cutoff === cut && r.target_period === period)!)
    return { match, x: records(x), y: records(y) }
  })
  const { x = [], y = [], match } = q.data || {}
  const modelNames = (m: Model) =>
    title(m.family) + (m.role === "selected" || m.role === "primary" ? " · selected" : "")
  const scope = (m: Model) => (m.stage ? "Month " + m.stage : m.horizon + (m.task === "scenario" ? "Q" : "M"))
  const set = (id: string) => {
    choose(id)
    setPeer("")
  }
  const taskNames = {
    monthly: "Forecast",
    scenario: "Scenario",
    nowcast: "Nowcast",
  }
  const name = (m: Model) =>
    taskNames[m.task] +
    " · " +
    targets[m.target] +
    (m.target === "usa_cpi" || m.target === "ind_cpi" ? "" : " · US")
  const dates = x.map((r) => r.target_period)
  const fq = model?.task === "monthly" ? "M" : "Q"
  const calendar = dates.length ? axisDates(dates[0], dates.at(-1)!, fq) : []
  const align = (rows: S["Origin"][], key: "actual" | "prediction" | "error") =>
    calendar.map((t) => rows.find((r) => r.target_period === t)?.[key] ?? null)
  return (
    <>
      <Header title="Model Lab"></Header>
      <Wait q={catalog}>
        {model && baseline ? (
          <>
            <div className="filters">
              <Select
                label="Study"
                value={model.task + model.target}
                options={Object.fromEntries(choices.map((m) => [m.task + m.target, name(m)]))}
                onChange={(k) => {
                  const picks = choices.filter((m) => m.task + m.target === k)
                  set(
                    (picks.find((m) => ["selected", "primary", "conditional"].includes(m.role)) || picks[0])
                      .model_id,
                  )
                }}
              />
              <Select
                label="Horizon or stage"
                value={scope(model)}
                options={Object.fromEntries(related.map((m) => [scope(m), scope(m)]))}
                onChange={(k) => {
                  const picks = related.filter((m) => scope(m) === k)
                  set((picks.find((m) => m.family === model.family) || picks[0]).model_id)
                }}
              />
              <Select
                label="Model"
                value={model.model_id}
                options={Object.fromEntries(comparable.map((m) => [m.model_id, modelNames(m)]))}
                onChange={set}
              />
              <span className="muted">vs</span>
              <Select
                label="Benchmark"
                value={baseline.model_id}
                options={Object.fromEntries(alternatives.map((m) => [m.model_id, title(m.family)]))}
                onChange={setPeer}
              />
            </div>
            <Wait q={q}>
              {match && (
                <>
                  <Section
                    title="Matched backtest"
                    sub={
                      period(match.start) +
                      " – " +
                      period(match.end) +
                      " · " +
                      match.left_metrics.n +
                      " matched test origins"
                    }
                    actions={<Methods />}
                  >
                    <Table
                      caption="Matched evaluation"
                      headers={[
                        "Model",
                        "MAE",
                        "RMSE",
                        "Bias",
                        "Direction",
                        "80% coverage / width",
                        "95% coverage / width",
                      ]}
                      rows={[match.left_metrics, match.right_metrics].map((m, i) => [
                        title((i ? baseline : model).family),
                        fmt(m.mae, 3),
                        fmt(m.rmse, 3),
                        pp(m.bias, 3),
                        share(m.direction),
                        ...[80, 95].map((n) =>
                          m.intervals[n]
                            ? share(m.intervals[n].coverage) + " / " + fmt(m.intervals[n].width)
                            : "—",
                        ),
                      ])}
                    />
                    <p className="caption">
                      {match.left_metrics.mae >= match.right_metrics.mae
                        ? "No MAE advantage over " + title(baseline.family) + "."
                        : "Lower test MAE by " +
                          fmt(match.right_metrics.mae - match.left_metrics.mae, 3) +
                          " pp."}{" "}
                      Errors and interval widths in percentage points.
                    </p>
                    <Chart
                      title="Matched actuals and estimates"
                      story="Each estimate is paired with what actually happened for the same period. The closer it sits to the actual line, the smaller the miss. Compare the two methods during sharp turns, when simply carrying forward the last value can be slow to catch up."
                      dates={calendar}
                      freq={fq}
                      unit="%"
                      traces={[
                        { name: "Actual", values: align(x, "actual") },
                        {
                          name: title(model.family),
                          values: align(x, "prediction"),
                          style: "forecast",
                        },
                        {
                          name: title(baseline.family),
                          values: align(y, "prediction"),
                          style: "estimate",
                        },
                      ]}
                    />
                  </Section>
                  <Section title="Signed residuals" sub="Prediction minus actual">
                    <Chart
                      title="Errors"
                      story="Bars above zero mean the model guessed too high. Bars below zero mean it guessed too low, and longer bars mean bigger misses. A run of bars on one side means the errors kept going in the same direction."
                      dates={calendar}
                      freq={fq}
                      unit="pp"
                      height={210}
                      traces={[
                        {
                          name: title(model.family),
                          style: "bar",
                          values: align(x, "error"),
                        },
                      ]}
                    />
                  </Section>
                  <Section
                    title="Evaluation by stage or horizon"
                    sub={model.version + " · trained through " + period(model.training_end, fq)}
                  >
                    <Table
                      caption="All model windows"
                      headers={["Window", "Test n", "MAE", "RMSE", "vs persistence", "Training cutoff"]}
                      rows={related
                        .filter((m) => m.family === model.family)
                        .sort((a, b) => scope(a).localeCompare(scope(b)))
                        .map((m) => [
                          scope(m),
                          m.scores.n,
                          fmt(m.scores.mae, 3),
                          fmt(m.scores.rmse, 3),
                          share(m.scores.skill_vs_persistence),
                          period(m.training_cutoff),
                        ])}
                    />
                    <p className="caption">
                      Inputs · {model.features.join(", ")} · {title(model.role)} ·{" "}
                      {title(model.inference_status)} for inference
                    </p>
                  </Section>
                </>
              )}
            </Wait>
          </>
        ) : (
          <Empty />
        )}
      </Wait>
    </>
  )
}
