"use client"
import { useEffect, useState } from "react"
import { Factory, Landmark, Users, Wallet, RotateCcw } from "lucide-react"
import { Chart } from "@/lib/chart"
import { request, S } from "@/lib/api"
import {
  Country,
  Header,
  Section,
  Stats,
  Seg,
  Wait,
  Empty,
  Table,
  Methods,
  useQuery,
  useWork,
} from "@/lib/ui"
import { pct, pp, period, fmt } from "@/lib/format"
import "./perspectives.css"

const lenses = [
  ["household", "Households", Wallet],
  ["industry", "Industry", Factory],
  ["person", "Per person", Users],
  ["debt", "Public debt", Landmark],
] as const

type Settings = S["Assumptions"]
type Panel = S["Perspectives"]
type Row = S["PeriodPair"]
export const initial: Settings = { years: 5, pay_raise: 4, spending: 80, nominal_growth: 5, balance_shift: 1 }

export function Perspectives() {
  const w = useWork()
  const lens = lenses.find(([id]) => id === w.id)?.[0] ?? "household"
  const settings = w.examples?.[w.country] ?? initial
  const [active, setActive] = useState(settings)
  // Wait for the slider to settle before querying, and retain the previous plot during the request.
  const [prior, retain] = useState<Panel>()
  useEffect(() => {
    const timer = setTimeout(() => setActive(settings), 160)
    return () => clearTimeout(timer)
  }, [settings])
  const q = useQuery("perspectives" + w.country + JSON.stringify(active), (s) =>
    request("perspectives", { country: w.country, ...active }, s),
  )
  useEffect(() => {
    if (q.data) retain(q.data)
  }, [q.data])
  const data = q.data ?? prior
  const pending = q.loading || settings !== active
  const interactive = lens === "household" || lens === "debt"
  function set(patch: Partial<Settings>) {
    w.rememberExample?.({ ...settings, ...patch })
  }
  return (
    <>
      <Header title="Perspectives">
        <Country />
      </Header>
      <div className="lens-nav" role="group" aria-label="Economic perspective">
        {lenses.map(([key, name, Icon]) => (
          <button
            key={key}
            aria-pressed={key === lens}
            onClick={() => {
              if (key !== lens) w.go("perspectives", w.country, key)
            }}
          >
            <Icon />
            {name}
          </button>
        ))}
      </div>
      <Wait q={{ ...q, loading: q.loading && !data }} height={420}>
        {data && (
          <div className="lens-body" aria-busy={pending}>
            {interactive && (
              <ScenarioInputs
                budget={lens === "household"}
                settings={settings}
                change={set}
                pending={pending}
              />
            )}
            <div className="lens-chart">
              {lens === "household" ? (
                <Household data={data} />
              ) : lens === "debt" ? (
                <Debt data={data} />
              ) : (
                <Activity data={data} industry={lens === "industry"} />
              )}
            </div>
          </div>
        )}
      </Wait>
    </>
  )
}

function Slider({
  label,
  value,
  unit,
  min,
  max,
  step,
  onChange,
}: {
  label: string
  value: number
  unit: string
  min: number
  max: number
  step: number
  onChange: (n: number) => void
}) {
  const signed = (n: number) => fmt(n, Number.isInteger(n) ? 0 : 2, unit)
  return (
    <label className="lens-control">
      <span>
        {label}
        <output>{signed(value)}</output>
      </span>
      <input
        type="range"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={signed(value)}
        onChange={(e) => onChange(e.target.valueAsNumber)}
      />
      <small>
        <span>{signed(min)}</span>
        <span>{signed(max)}</span>
      </small>
    </label>
  )
}

function ScenarioInputs({
  budget,
  settings: a,
  change,
  pending,
}: {
  budget: boolean
  settings: Settings
  change: (v: Partial<Settings>) => void
  pending: boolean
}) {
  const { country } = useWork()
  const reset = () =>
    change(
      budget
        ? { years: initial.years, pay_raise: initial.pay_raise, spending: initial.spending }
        : { nominal_growth: initial.nominal_growth, balance_shift: initial.balance_shift },
    )
  return (
    <Section
      className="lens-inputs"
      title="Assumptions"
      sub="Illustration only"
      actions={
        <button className="textlink" onClick={reset}>
          <RotateCcw />
          Reset
        </button>
      }
    >
      {budget ? (
        <>
          <p>
            Start with {country === "IND" ? "₹100" : "$100"} in monthly pay. Choose how much went towards a
            basket of goods and services.
          </p>
          <Slider
            label="Starting expenses"
            unit="%"
            value={a.spending}
            min={30}
            max={100}
            step={1}
            onChange={(spending) => change({ spending })}
          />
          <Slider
            label="Annual pay change"
            unit="%"
            value={a.pay_raise}
            min={-10}
            max={25}
            step={0.25}
            onChange={(pay_raise) => change({ pay_raise })}
          />
          <div className="lens-period">
            <span>Look back</span>
            <Seg
              label="Budget window"
              value={a.years + "Y"}
              onChange={(v) => change({ years: Number(v[0]) as Settings["years"] })}
              options={["1Y", "3Y", "5Y"]}
            />
          </div>
          <p>
            Pay changes once a year on the anniversary of the start month. Expenses follow the historical
            consumer price index.
          </p>
        </>
      ) : (
        <>
          <p>
            Start from published debt and budget figures. Test how a different annual budget would change the
            debt burden.
          </p>
          <Slider
            label="Nominal GDP growth"
            unit="%"
            min={-5}
            max={15}
            step={0.25}
            value={a.nominal_growth}
            onChange={(nominal_growth) => change({ nominal_growth })}
          />
          <Slider
            label="Balance adjustment"
            unit=" pp"
            min={-5}
            max={5}
            step={0.25}
            value={a.balance_shift}
            onChange={(balance_shift) => change({ balance_shift })}
          />
          <p>
            Nominal growth includes price changes. A positive adjustment narrows a deficit or increases a
            surplus by the selected number of percentage points of GDP.
          </p>
        </>
      )}
      <div className="lens-save" role="status">
        {pending ? "Updating the illustration…" : "These assumptions carry into this economy’s PDF."}
      </div>
    </Section>
  )
}

function Household({ data }: { data: Panel }) {
  const [mode, set] = useState("Pay & costs")
  const b = data.budget
  if (!b) return <Empty title="The starting price index is unavailable" text="Try a shorter window." />
  const rows = b.months
  const end = rows.at(-1)!
  const a = data.assumptions
  const start = period(rows[0].period, "M"),
    last = period(end.period, "M")
  const spare = end.second == null || end.first == null ? null : end.first - end.second
  const initialMargin = 100 - a.spending
  return (
    <Section
      title="Could pay keep up with prices?"
      sub={start + " – " + last + " · Historical prices and hypothetical pay"}
      actions={
        <Seg label="Household view" value={mode} onChange={set} options={["Pay & costs", "Money left"]} />
      }
    >
      <Stats
        items={[
          ["Final pay", fmt(end.first), "Starting pay = 100"],
          ["Final expenses", fmt(end.second), "Same basket"],
          ["Money left", fmt(spare), "Started at " + fmt(initialMargin)],
          ["Pay to match prices", pct(b.break_even_raise), "Annual growth needed"],
        ]}
      />
      <Chart
        title="Household budget"
        freq="M"
        dates={rows.map((x) => x.period)}
        unit="per 100 of starting pay"
        height={287}
        traces={
          mode === "Pay & costs"
            ? [
                { name: "Illustrative pay", values: rows.map((x) => x.first), style: "estimate" },
                { name: "Cost of the basket", values: rows.map((x) => x.second) },
              ]
            : [
                {
                  name: "Pay minus expenses",
                  values: rows.map((x) => (x.second == null || x.first == null ? null : x.first - x.second)),
                  style: "bar",
                },
              ]
        }
        story={
          (spare == null
            ? "The last month is missing a price reading."
            : spare < 0
              ? "In " + last + ", the budget fell short by " + fmt(-spare) + " for every 100 of starting pay."
              : "In " +
                last +
                ", " +
                fmt(spare) +
                " remained after expenses, compared with " +
                fmt(initialMargin) +
                " at the start.") +
          (b.shortfalls
            ? " Expenses exceeded pay in " +
              b.shortfalls +
              " of " +
              b.observed_months +
              " months with readings."
            : " Pay covered expenses in all " + b.observed_months + " months with readings.") +
          (b.observed_months < rows.length
            ? " Missing months are excluded."
            : " Your own costs depend on what you buy.")
        }
      />
      <div className="chartfoot">
        <span>
          {data.country === "IND"
            ? "MoSPI · Linked All India Combined CPI"
            : "BLS via FRED · CPI-U, unadjusted"}{" "}
          · Monthly
        </span>
        <Methods />
      </div>
      <Ledger rows={rows} freq="M" labels={["Pay", "Expenses", "Money left"]} />
    </Section>
  )
}

function Debt({ data }: { data: Panel }) {
  const [mode, set] = useState("Both paths")
  const d = data.debt,
    a = data.assumptions
  if (!d) return <Empty title="No matched debt and budget release" />
  const rows = d.years,
    last = rows.at(-1)!,
    start = rows[0],
    fiscal = data.country === "IND"
  const date = (r: Row) => period(r.period, "A", fiscal)
  const gap = last.second! - last.first!
  return (
    <Section
      title="How much does the deficit matter?"
      sub={
        "IMF starting year · " +
        date(start) +
        (d.freshness === "stale" ? " · Older reporting period" : "") +
        " · Five-year illustration"
      }
      actions={<Seg label="Debt view" value={mode} onChange={set} options={["Both paths", "Difference"]} />}
    >
      <Stats
        items={[
          ["Starting debt", pct(start.first), "Share of GDP"],
          ["Budget balance", pct(d.balance), "Negative = deficit"],
          ["Adjusted balance", pct(d.balance + a.balance_shift), "Share of GDP"],
          ["Stabilising balance", pct(d.stabilising_balance), "Keeps starting ratio flat"],
        ]}
      />
      <Chart
        title="Government debt paths"
        dates={rows.map((x) => x.period)}
        freq="A"
        fiscal={fiscal}
        height={287}
        unit={mode === "Both paths" ? "% of GDP" : "pp"}
        traces={
          mode === "Both paths"
            ? [
                { name: "Original balance held", values: rows.map((r) => r.first), style: "estimate" },
                { name: "Adjusted balance", values: rows.map((r) => r.second), style: "forecast" },
              ]
            : [
                {
                  name: "Adjusted minus original",
                  style: "bar",
                  values: rows.map((r) => r.second! - r.first!),
                },
              ]
        }
        story={
          "In " +
          date(last) +
          ", debt would equal " +
          pct(last.second) +
          " of GDP with the adjustment, versus " +
          pct(last.first) +
          " if the starting balance continued. " +
          (Math.abs(gap) < 1e-8
            ? "The paths coincide when the adjustment is zero."
            : "That leaves the debt ratio " +
              fmt(Math.abs(gap)) +
              " percentage points " +
              (gap > 0 ? "higher." : "lower.")) +
          " Only the starting year is observed. Both paths ignore changes in debt outside the budget."
        }
      />
      <div className="chartfoot">
        <span>
          IMF WEO · {d.edition?.split("@").at(-1)?.slice(0, 10)} · Illustrative paths, no IMF forecasts
        </span>
        <Methods />
      </div>
      <Ledger
        rows={rows}
        freq="A"
        fiscal={fiscal}
        labels={["Original (%)", "Adjusted (%)", "Difference (pp)"]}
        reverse
      />
    </Section>
  )
}

function Activity({ data, industry }: { data: Panel; industry: boolean }) {
  const [view, setView] = useState("Growth rates")
  const [span, setSpan] = useState(industry ? "5Y" : "10Y")
  const all = industry ? data.industry : data.per_person
  const frequency = industry ? "Q" : "A",
    fiscal = industry && data.country === "IND"
  const windows = ["3Y", "5Y", "10Y"].filter((v) => (industry ? 4 : 1) * Number.parseInt(v) < all.length)
  const active = windows.includes(span) ? span : "All"
  const rows = active === "All" ? all : all.slice(-(industry ? 4 : 1) * Number.parseInt(active))
  const matched = rows.filter((x) => x.first != null && x.second != null)
  const last = matched.at(-1)
  if (!last) return <Empty title="No comparable periods" />
  const gap = last.second! - last.first!
  const series = industry ? "Industry" : "GDP per person"
  const latest = period(last.period, frequency, fiscal)
  const faster = matched.filter((r) => r.second! > r.first!).length
  const mean = matched.reduce((s, r) => s + r.second! - r.first!, 0) / matched.length
  const [subject, detail] = industry
    ? [
        "Industry",
        "GDP also covers services and other sectors, so industry can slow while the wider economy keeps growing.",
      ]
    : [
        "Output per person",
        "Population growth can spread gains across more people. Average output tells us little about how those gains were shared.",
      ]
  return (
    <Section
      title={industry ? "Is industry keeping pace with the economy?" : "How did output per person change?"}
      sub={
        industry ? "Annual changes over matching quarters" : "Real output · Annual changes in constant prices"
      }
      actions={<Seg label="Growth history" value={active} onChange={setSpan} options={[...windows, "All"]} />}
    >
      <Stats
        items={[
          ["Real GDP", pct(last.first), latest],
          [series, pct(last.second), latest],
          ["Latest gap", pp(gap), series + " minus GDP"],
          ["Average gap", pp(mean), matched.length + " matched periods"],
        ]}
      />
      <div className="lens-mode">
        <Seg label="Growth display" options={["Growth rates", "Gap"]} value={view} onChange={setView} />
      </div>
      <Chart
        title={series + " and economic growth"}
        dates={rows.map((x) => x.period)}
        freq={frequency}
        fiscal={fiscal}
        zoom={rows.length > 12}
        unit={view === "Gap" ? "pp" : "%"}
        height={280}
        traces={
          view === "Gap"
            ? [
                {
                  name: series + " minus GDP growth",
                  style: "bar",
                  values: rows.map((r) => (r.first == null || r.second == null ? null : r.second - r.first)),
                },
              ]
            : [
                { name: "Real GDP", values: rows.map((r) => r.first) },
                { name: series, values: rows.map((r) => r.second) },
              ]
        }
        story={
          subject +
          (faster === 0
            ? " never outpaced GDP over the " + matched.length + " matched "
            : " grew faster than GDP in " + faster + " of " + matched.length + " matched ") +
          (industry ? "quarters" : "years") +
          ". In " +
          latest +
          ", its growth rate was " +
          (Math.abs(gap) < 0.005
            ? "about the same as GDP growth."
            : fmt(Math.abs(gap)) + " percentage points " + (gap > 0 ? "higher." : "lower.")) +
          " " +
          detail
        }
      />
      <div className="chartfoot">
        <span>
          {industry
            ? (fiscal
                ? "MoSPI · Fiscal quarters · 2022–23 base"
                : "BEA and Federal Reserve via FRED · Calendar quarters") +
              " · Three complete months per quarter"
            : "World Bank WDI · Annual reporting labels · Constant 2015 USD per person"}
        </span>
        <Methods />
      </div>
      <Ledger
        rows={rows}
        freq={frequency}
        fiscal={fiscal}
        labels={["GDP (%)", series + " (%)", "Gap (pp)"]}
        reverse
      />
    </Section>
  )
}

function Ledger({
  rows,
  labels,
  freq,
  fiscal = false,
  reverse = false,
}: {
  rows: Row[]
  labels: string[]
  freq: string
  fiscal?: boolean
  reverse?: boolean
}) {
  return (
    <details className="lens-ledger">
      <summary>Period breakdown</summary>
      <Table
        caption="Perspective details"
        headers={["Period", ...labels]}
        rows={[...rows]
          .reverse()
          .map((x) => [
            period(x.period, freq, fiscal),
            fmt(x.first),
            fmt(x.second),
            x.first == null || x.second == null
              ? "—"
              : fmt(reverse ? x.second - x.first : x.first - x.second),
          ])}
      />
    </details>
  )
}
