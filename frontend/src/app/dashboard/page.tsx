"use client"
import "./workspace.css"
import { useState, useEffect } from "react"
import {
  Activity,
  ArrowRight,
  BookOpen,
  ChevronRight,
  Columns2,
  Database,
  FileDown,
  FlaskConical,
  Globe2,
  Layers,
  LayoutDashboard,
  Menu,
  PanelsTopLeft,
  PanelLeft,
  PanelLeftClose,
  RefreshCw,
  Search,
  SlidersHorizontal,
  TrendingUp,
  Workflow,
} from "lucide-react"
import { MotionConfig, motion } from "framer-motion"
import { ThemeSwitch } from "@/lib/theme"
import { Mark } from "@/lib/mark"
import { Dialog, Page, Workspace, useQuery, useWork, Wait, Note } from "@/lib/ui"
import { ReportDialog } from "@/lib/report-dialog"
import { S, api, clearCache, required, all } from "@/lib/api"
import { category, economies, period, stamp } from "@/lib/format"
import { Perspectives } from "@/screens/perspectives"
import { Overview, Explore, Compare } from "@/screens/economies"
import { Nowcasting, Forecasts, Lab } from "@/screens/predictions"
import { Inflation, Regimes, Scenarios, Observatory } from "@/screens/analysis"

const groups = [
  {
    label: "Workspace",
    pages: [
      ["overview", "Overview", LayoutDashboard],
      ["explorer", "Country Explorer", Globe2],
      ["compare", "Compare", Columns2],
    ],
  },
  {
    label: "Research",
    pages: [
      ["perspectives", "Perspectives", PanelsTopLeft],
      ["nowcasting", "Nowcasting", Activity],
      ["forecasts", "Forecasts", TrendingUp],
      ["inflation", "Inflation Lab", Layers],
      ["regimes", "Regime Analysis", Workflow],
      ["scenarios", "Scenario Studio", SlidersHorizontal],
    ],
  },
  {
    label: "Validation",
    pages: [
      ["models", "Model Lab", FlaskConical],
      ["observatory", "Data Observatory", Database],
    ],
  },
] as const
const pages = groups.flatMap((g) => [...g.pages] as Array<readonly [Page, string, typeof Activity]>)
const screens = {
  overview: Overview,
  explorer: Explore,
  compare: Compare,
  perspectives: Perspectives,
  nowcasting: Nowcasting,
  forecasts: Forecasts,
  inflation: Inflation,
  regimes: Regimes,
  scenarios: Scenarios,
  models: Lab,
  observatory: Observatory,
}
const usOnly = (page: Page) => page === "nowcasting" || page === "scenarios"
export default function Terminal() {
  const [page, setPage] = useState<Page>("overview"),
    [country, choose] = useState("USA"),
    [id, setId] = useState<string>()
  const [collapsed, collapse] = useState(false),
    [mobile, open] = useState(false),
    [popup, show] = useState(""),
    [tick, setTick] = useState(0)
  const [examples, setExamples] = useState<Record<string, S["Assumptions"]>>({})
  const [scenario, rememberScenario] = useState<S["Spec"]>()
  const query = useQuery("status" + tick, async (s) => {
    const result = await api("status", {}, s)
    return { health: required(result), status: result.status, snapshot: result.snapshot_id }
  })
  function go(view: Page, c = usOnly(view) ? "USA" : country, series?: string) {
    const state = new URLSearchParams({ view, country: c })
    if (series) state.set("id", series)
    history.pushState({}, "", "?" + state)
    setPage(view)
    choose(c)
    setId(series)
    open(false)
    show("")
    window.scrollTo(0, 0)
  }
  useEffect(() => {
    function read() {
      const u = new URLSearchParams(location.search),
        p = u.get("view"),
        c = u.get("country"),
        i = u.get("id")
      setPage(p && Object.hasOwn(screens, p) ? (p as Page) : "overview")
      choose(c && Object.hasOwn(economies, c) ? c : "USA")
      setId(c && Object.hasOwn(economies, c) && i && /^[\w.-]+$/.test(i) ? i : undefined)
      show("")
      open(false)
    }
    function key(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        show("search")
      }
      if (e.key === "Escape") open(false)
    }
    read()
    try {
      collapse(localStorage.getItem("meridian-nav") === "small")
    } catch {
      /* Storage disabled */
    }
    window.addEventListener("popstate", read)
    window.addEventListener("keydown", key)
    return () => {
      window.removeEventListener("popstate", read)
      window.removeEventListener("keydown", key)
    }
  }, [])
  const health = query.data?.health
  const Active = screens[page]
  const retry = () => {
    rememberScenario(undefined)
    setExamples({})
    clearCache()
    setTick((n) => n + 1)
  }
  const nav = (
    <>
      {groups.map((g) => (
        <div className="navgroup" key={g.label}>
          <div className="groupname">{g.label}</div>
          {g.pages.map(([key, name, Icon]) => (
            <a
              key={key}
              href={"?view=" + key + "&country=" + (usOnly(key) ? "USA" : country)}
              aria-label={name}
              title={usOnly(key) ? name + " · United States" : name}
              aria-current={page === key ? "page" : undefined}
              onClick={(e) => {
                if (!e.ctrlKey && !e.metaKey) {
                  e.preventDefault()
                  go(key)
                }
              }}
            >
              <Icon />
              <span>{name}</span>
              {usOnly(key) && (
                <span className="us-only" aria-hidden="true">
                  US
                </span>
              )}
            </a>
          ))}
        </div>
      ))}
    </>
  )
  return (
    <MotionConfig reducedMotion="user">
      <Workspace.Provider
        value={{
          page,
          country,
          examples,
          rememberExample: (settings) => setExamples((current) => ({ ...current, [country]: settings })),
          rememberScenario,
          setCountry: (c) => go(page, c, page === "perspectives" ? id : undefined),
          go,
          health,
          id,
          retry,
          help: () => show("help"),
          tick,
        }}
      >
        <div className={"shell " + (collapsed ? "collapsed" : "")}>
          <a className="skip" href="#content">
            Skip to research
          </a>
          <aside>
            <a className="brand" href="/" aria-label="Meridian home">
              <Mark />
              <b>MERIDIAN</b>
            </a>
            <nav aria-label="Research">{nav}</nav>
            <div className="sidebottom">
              <button onClick={() => show("help")} title="Methodology" aria-label="Methodology">
                <BookOpen />
                <span>Methodology</span>
              </button>
              <button
                aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
                title={collapsed ? "Expand navigation" : "Collapse navigation"}
                onClick={() => {
                  collapse(!collapsed)
                  try {
                    localStorage.setItem("meridian-nav", collapsed ? "full" : "small")
                  } catch {
                    /* Storage disabled */
                  }
                }}
              >
                {collapsed ? <PanelLeft /> : <PanelLeftClose />}
                <span>Collapse sidebar</span>
              </button>
            </div>
          </aside>
          <div className="workspace">
            <header className="topbar">
              <button className="mobile icon" aria-label="Open navigation" onClick={() => open(true)}>
                <Menu />
              </button>
              <a className="mobile minibrand" href="/" aria-label="Meridian home">
                <Mark />
                MERIDIAN
              </a>
              <button className="search" aria-label="Search workspace" onClick={() => show("search")}>
                <Search />
                <span>Search indicators and tools…</span>
                <kbd>Ctrl K</kbd>
              </button>
              <div className="rightbar">
                <ThemeSwitch />
                <button
                  className="report-trigger"
                  title="Export PDF"
                  aria-label="Export PDF"
                  disabled={!health?.registry_id || query.data?.status === "stale"}
                  onClick={() => show("report")}
                >
                  <FileDown />
                  <span>Export PDF</span>
                </button>
                <button className="icon" title="Reload snapshot" aria-label="Reload snapshot" onClick={retry}>
                  <RefreshCw className={query.loading ? "animate-spin" : ""} />
                </button>
              </div>
            </header>
            <main id="content">
              {query.data?.status === "stale" && (
                <Note warn>
                  Showing the last verified snapshot. Check the Data Observatory before interpreting model
                  output.
                </Note>
              )}
              <Wait q={query} height={410}>
                {health && (
                  <motion.div
                    key={page + country + id + tick}
                    initial={{ opacity: 0.75, y: 3 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.14 }}
                  >
                    <Active />
                  </motion.div>
                )}
              </Wait>
              <footer>
                <span>
                  MERIDIAN <em>/</em> Quantitative Economic Intelligence
                </span>
                <button onClick={() => go("observatory")}>
                  {health ? "Data as of " + period(health.review_day) : "Data Observatory"}
                  <ChevronRight />
                </button>
              </footer>
            </main>
          </div>
          {mobile && (
            <Dialog title="MERIDIAN" onClose={() => open(false)}>
              <nav className="mobile-nav" aria-label="Mobile research">
                {nav}
              </nav>
            </Dialog>
          )}
          {popup === "report" && query.data?.snapshot && health?.registry_id && (
            <ReportDialog
              scenario={scenario}
              snapshot={query.data.snapshot}
              registry={health.registry_id}
              close={() => show("")}
            />
          )}
          {popup === "search" && <SearchDialog close={() => show("")} />}
          {popup === "help" && <Guide close={() => show("")} />}
        </div>
      </Workspace.Provider>
    </MotionConfig>
  )
}

function SearchDialog({ close }: { close: () => void }) {
  const [text, setText] = useState(""),
    [index, setIndex] = useState(0)
  const { go } = useWork()
  const q = useQuery("catalog", (s) => all("series", {}, s))
  const hits = [
    ...pages.map(([p, name]) => ({
      label: name,
      kind: "Tool",
      action: () => go(p),
    })),
    ...Object.entries(economies).map(([c, name]) => ({
      label: name,
      kind: c,
      action: () => go("explorer", c),
    })),
    ...(q.data || []).map(({ definition: d }) => ({
      label: category(d),
      kind: d.country_iso3 + " " + d.provider_series_id,
      action: () => go("explorer", d.country_iso3, d.series_id),
    })),
  ]
    .filter((x) => (x.label + " " + x.kind).toLowerCase().includes(text.toLowerCase()))
    .slice(0, 9)
  return (
    <Dialog title="Search workspace" onClose={close}>
      <input
        autoFocus
        className="searchfield"
        aria-label="Search terms"
        placeholder="Try GDP, CPI or India"
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setIndex(0)
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") hits[index]?.action()
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault()
            setIndex((i) => Math.max(0, Math.min(hits.length - 1, i + (e.key === "ArrowDown" ? 1 : -1))))
          }
        }}
      />
      <span className="sr-only" aria-live="polite">
        {hits[index]?.label} {hits[index]?.kind}
      </span>
      <div className="searchlist">
        {hits.map((x, i) => (
          <button className={i === index ? "active" : ""} key={x.label + x.kind + i} onClick={x.action}>
            <span>{x.label}</span>
            <small>{x.kind}</small>
          </button>
        ))}
        {!hits.length && (
          <div className="note">
            {q.loading ? "Loading series…" : q.error || "No matching tools, series or economies."}
          </div>
        )}
      </div>
    </Dialog>
  )
}
const help: Record<Page, string> = {
  perspectives:
    "Household pay rises once a year while basket costs use observed monthly CPI. Industry compares the average of three monthly production readings with the same quarter one year earlier. Output per person uses annual constant-dollar data. Public debt is a five-year accounting example with fixed nominal growth and net lending. Neither example estimates a causal effect.",
  overview:
    "The headline strip shows the latest complete observations and the change in each displayed rate from its previous period. GDP and inflation are year-over-year changes. The chart pairs GDP with quarter-end inflation only.",
  explorer:
    "Each chart preserves one provider, base and frequency. Growth compares compatible index levels. Percentage-point differences compare rates. An information date filters by evidence available then, and may remove latest-revised series entirely.",
  compare:
    "World Bank years are national reporting labels. Use the levels descriptively. Government ratios are historical IMF WEO values, with different calendars kept separate. Annual values are never interpolated.",
  nowcasting:
    "The Ridge bridge uses earlier real GDP and available payroll growth to estimate the first GDP release. ALFRED information dates are retrospective reconstructions. The intervals use earlier released errors at the same stage.",
  forecasts:
    "Forecast lead is measured from the issue month. Training history ends one month earlier. Evaluation used latest revisions with a one-month embargo. Ranges are calibrated separately by horizon and may miss structural changes.",
  inflation:
    "BLS unadjusted effects on annual CPI come from release Table 7. Monthly relative importance is context only. India’s provisional national division rates are separate from linked headline history. Missing effects are never set to zero.",
  regimes:
    "The rule uses changes in two-quarter averages of GDP and quarter-end CPI growth. A movement within 0.10 pp of zero is near threshold. Statistical assignments are descriptive. Offline PELT boundaries use both sides of each candidate.",
  scenarios:
    "Only one quarterly exposure changes. The model holds other inputs flat and evolves GDP using a fitted lag. Ranges use paired block resampling. Coefficient signs are unstable. These are conditional associations with no policy interpretation.",
  models:
    "Champion choices precede the test period. Mean absolute error and RMSE are in percentage points. Bias is prediction minus actual. Matched comparisons require identical dates, outcomes, horizons, snapshot and evaluation definitions.",
  observatory:
    "A completed check can leave historical series stale. Review windows use the last complete period. A first-seen date shows when Meridian first received that version. Coverage counts can differ between the analytical views and the warehouse.",
}
function Guide({ close }: { close: () => void }) {
  const w = useWork()
  return (
    <Dialog title="Research methodology" onClose={close}>
      <div className="prose">
        <h3>{pages.find((x) => x[0] === w.page)?.[1]}</h3>
        <p>{help[w.page]}</p>
        <h3>Reading the data</h3>
        <p>
          YoY compares the previous year. MoM and QoQ compare the preceding month and quarter. “pp” means
          percentage points. Arrows show direction only.
        </p>
        <p>
          Blank cells indicate unavailable evidence. Dashed lines and distinct points separate estimates from
          reported history. Use a chart’s table control for exact periods and values.
        </p>
        <h3>Data as of</h3>
        <p>
          {w.health ? stamp(w.health.last_refresh) : "No connection"}. No automatic live feed. Check
          attribution and provider terms before sharing results.
        </p>
        <button className="control" onClick={() => w.go("observatory")}>
          Data Observatory <ArrowRight />
        </button>
      </div>
    </Dialog>
  )
}
