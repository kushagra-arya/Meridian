import type { S } from "./api"
export const economies: Record<string, string> = {
  USA: "United States",
  IND: "India",
}
export const countries = Object.keys(economies)
export const annual: Record<string, string> = {
  real_gdp_growth: "Real GDP growth",
  cpi_inflation: "CPI inflation",
  unemployment_ilo: "Unemployment",
  trade_share: "Trade / GDP",
  current_account_share: "Current account / GDP",
  real_gdp_per_capita: "Real GDP per capita",
  life_expectancy_at_birth: "Life expectancy",
  population: "Population",
  general_gov_gross_debt: "Government debt / GDP",
  general_gov_net_lending: "Fiscal balance / GDP",
}
export const targets: Record<string, string> = {
  usa_ip: "Industrial production",
  usa_unemployment: "Unemployment",
  usa_cpi: "US CPI inflation",
  ind_cpi: "India CPI inflation",
  real_gdp_yoy: "Real GDP growth",
}
export const titles: Record<string, string> = {
  ...annual,
  ...targets,
  real_gdp: "Real GDP",
  cpi_headline: "Headline CPI",
  cpi_sa: "Headline CPI · SA",
  industrial_production: "Industrial production",
  effective_funds: "Fed funds rate",
  iip_overall: "Industrial production",
  repo_week_end: "Repo rate",
  nonfarm_payrolls: "Nonfarm payrolls",
  cpi_food: "Food CPI",
  cpi_energy: "Energy CPI",
  pca_ridge: "PCA + Ridge",
  lightgbm: "LightGBM",
  lag_ridge: "GDP-only Ridge",
  qtd_ridge: "Quarter-to-date Ridge",
  flat_path_ridge: "Conditional Ridge",
  average: "Historical mean",
  ets: "ETS",
  elastic_net: "Elastic Net",
  inflationary_slowdown: "Inflationary slowdown",
  inflationary_expansion: "Inflationary expansion",
  disinflationary_expansion: "Disinflationary expansion",
  disinflationary_slowdown: "Disinflationary slowdown",
  near_threshold: "Near threshold",
}
export const title = (s: string) => titles[s] ?? s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase())
export const label = (s: string) =>
  s
    .split(".")
    .map((x, i) =>
      i
        ? (
            { yoy: "YoY", mom: "MoM", qoq: "QoQ", change_pp: "Δ pp", monthly_mean: "Monthly mean" } as Record<
              string,
              string
            >
          )[x] || title(x)
        : title(x),
    )
    .join(" · ")
export const sources: Record<string, string> = {
  fred: "FRED",
  alfred: "ALFRED",
  wdi: "World Bank",
  imf: "IMF WEO",
  oecd: "OECD",
  mospi: "MoSPI",
  "mospi-release": "MoSPI releases",
  rbi: "RBI",
}
export const freq: Record<string, string> = {
  M: "Monthly",
  Q: "Quarterly",
  A: "Annual",
  W: "Weekly",
  D: "Daily",
  fortnightly: "Fortnightly",
}
export function num(v: unknown): number | null {
  if (typeof v !== "number" && (typeof v !== "string" || v.trim() === "")) return null
  return Number.isFinite(Number(v)) ? Number(v) : null
}
export function fmt(v: unknown, d = 2, suffix = "", sign = false) {
  const val = num(v)
  if (val === null) return "—"
  return (
    new Intl.NumberFormat("en-US", {
      minimumFractionDigits: d,
      maximumFractionDigits: d,
      signDisplay: sign ? "exceptZero" : "auto",
    })
      .format(val)
      .replace("-", "−") + suffix
  )
}
export const pct = (v: unknown, d = 2) => fmt(v, d, "%")
export const pp = (v: unknown, d = 2) => fmt(v, d, " pp", true)
export const share = (v: unknown) => (num(v) === null ? "—" : pct(Number(v) * 100, 1))
const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")
export function period(iso?: string | null, f = "D", fiscal = false) {
  if (!iso) return "—"
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number)
  if (!y || m < 1 || m > 12 || !m) return "—"
  if (f === "A") return fiscal ? "FY" + y + "–" + String(y + 1).slice(-2) : String(y)
  if (f === "Q")
    return fiscal
      ? "FY" +
          (y - Number(m < 4)) +
          "–" +
          String(y + Number(m >= 4)).slice(-2) +
          " Q" +
          (Math.floor(((m + 8) % 12) / 3) + 1)
      : "Q" + Math.ceil(m / 3) + " " + y
  if (f === "M") return months[m - 1] + " " + y
  return d + " " + months[m - 1] + " " + y
}
export const stamp = (iso?: string | null) =>
  iso
    ? period(iso) + (iso.length > 10 ? " · " + new Date(iso).toISOString().slice(11, 16) + " UTC" : "")
    : "Unreported"
export function shift(iso: string, n: number) {
  return new Date(Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1 + n, 1))
    .toISOString()
    .slice(0, 10)
}
export function quarterEnd(iso: string, n = 0) {
  return new Date(Date.UTC(Number(iso.slice(0, 4)), Math.ceil(Number(iso.slice(5, 7)) / 3) * 3 + 3 * n, 0))
    .toISOString()
    .slice(0, 10)
}
export const fiscal = (d: S["Definition"]) => /Apr/.test(d.period_convention)
export const category = (d: S["Definition"]) =>
  label(d.indicator) + " · " + freq[d.frequency] + " · " + sources[d.source]
export function axisDates(start: string, end: string, f: string) {
  if (f === "W" || f === "fortnightly") {
    const dates: string[] = []
    const days = f === "W" ? 7 : 14
    for (let t = Date.parse(start); t <= Date.parse(end) && dates.length < 2000; t += days * 86400000)
      dates.push(new Date(t).toISOString().slice(0, 10))
    return dates
  }
  const gap = ({ M: 1, A: 12, Q: 3 } as Record<string, number>)[f]
  if (!gap) return []
  const dates: string[] = []
  for (let t = start; t <= end && dates.length < 1000; t = shift(t, gap)) dates.push(t)
  return dates
}
export const val = (r?: S["Reading"]) => (r && !r.is_partial ? num(r.value) : null)
export function seriesGrid(s: S["Series"], start?: string, end?: string) {
  const dates = s.rows.map((x) => x.period_start)
  if (!dates.length) return { dates: [], values: [] }
  const cal = axisDates(start || dates[0], end || dates.at(-1)!, s.context.definition.frequency)
  // Preserve off-cycle dates in sparse manual extracts and leave absent slots empty.
  const grid = cal.length ? [...new Set([...cal, ...dates])].sort() : dates
  const data = new Map(s.rows.map((r) => [r.period_start, val(r)]))
  return { dates: grid, values: grid.map((t) => data.get(t) ?? null) }
}
export const metrics = {
  USA: [
    "fred.USA.real_gdp.yoy",
    "fred.USA.cpi_headline.yoy",
    "fred.USA.unemployment",
    "fred.USA.effective_funds",
  ],
  IND: [
    "mospi.IND.real_gdp_2022_23_current.yoy",
    "mospi.IND.cpi_headline_2024_linked.yoy",
    "mospi.IND.iip_overall_2022_23.yoy",
    "rbi.IND.repo_week_end",
  ],
}
export function targetId(t: string) {
  return (
    {
      usa_ip: "fred.USA.industrial_production.yoy",
      usa_unemployment: "fred.USA.unemployment",
      usa_cpi: metrics.USA[1],
      ind_cpi: metrics.IND[1],
    } as Record<string, string>
  )[t]
}
export function countryTarget(c: string) {
  return c === "USA" ? "usa_ip" : "ind_cpi"
}
// SVG marks and DOM legends use these variables directly. ECharts needs resolved colors.
export const palette = Array.from({ length: 10 }, (_, i) => "var(--series-" + (i + 1) + ")")
