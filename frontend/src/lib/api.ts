import type { components } from "./schema"
export type S = components["schemas"]
type Contract = {
  status: S["Health"]
  countries: S["CountryInfo"][]
  series: S["Coverage"][]
  observations: S["Series"]
  perspectives: S["Perspectives"]
  overview: Record<string, S["meridian__analytics__features__Summary"]>
  comparisons: S["Comparison"]
  outlooks: S["Outlook"]
  nowcasts: S["PredictionRecord"][]
  forecasts: S["PredictionRecord"][]
  models: S["Model"][]
  backtests: S["Origin"][]
  "backtests/compare": S["Match"]
  revisions: S["Revision"][]
  regimes: S["Result"]
  breaks: S["Study"]
  "inflation/decomposition": S["Month"]
  "inflation/purchasing-power": S["PurchasingPower"]
  "inflation/history": S["InflationHistory"][]
  scenarios: Record<string, S["Limit"]>
  sources: S["SourceHealth"][]
  quality: S["Quality"][]
  runs: S["Run"][]
}
export type Endpoint = keyof Contract
export type Params = Record<string, string | number | boolean | undefined | string[]>
export type State = "missing" | "partial" | "ready" | "stale" | "error" | "experimental" | "unsupported"
export type Reply<T> = {
  status: State
  warnings: string[]
  data: T | null
  snapshot_id: string
  total: number | null
  next_offset: number | null
}
export class Unavailable extends Error {}
export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Failed to load research data.")
const fields: Record<Endpoint | "simulation", string> = {
  status: "review_day",
  countries: "iso3",
  series: "definition",
  observations: "rows",
  perspectives: "assumptions",
  overview: "",
  comparisons: "panels",
  outlooks: "rows",
  nowcasts: "result",
  forecasts: "result",
  models: "model_id",
  backtests: "cutoff",
  "backtests/compare": "left_metrics",
  revisions: "event_id",
  regimes: "current",
  breaks: "segments",
  "inflation/decomposition": "headline",
  "inflation/purchasing-power": "months",
  "inflation/history": "points",
  scenarios: "",
  sources: "provider",
  quality: "series_id",
  runs: "run_id",
  simulation: "steps",
}
export function validate<T>(key: Endpoint | "simulation", input: unknown): Reply<T> {
  const r = input as Reply<T>
  const invalid = () => new Error("Unexpected API response. Check the research service version.")
  if (
    !r ||
    typeof r !== "object" ||
    !("schema_version" in r) ||
    r.schema_version !== 1 ||
    !["missing", "partial", "ready", "stale", "error", "experimental", "unsupported"].includes(r.status) ||
    !("data" in r) ||
    !Array.isArray(r.warnings) ||
    typeof r.snapshot_id !== "string" ||
    !/^[a-f0-9]{64}$/.test(r.snapshot_id)
  )
    throw invalid()
  if (r.status === "error")
    throw new Error("The research service reported an error. Check its status and retry.")
  const list = [
    "countries",
    "inflation/history",
    "series",
    "nowcasts",
    "forecasts",
    "models",
    "backtests",
    "revisions",
    "sources",
    "quality",
    "runs",
  ].includes(key)
  if (r.data == null) {
    if (!["missing", "unsupported", "error", "partial"].includes(r.status)) throw invalid()
    return r
  }
  if (typeof r.data !== "object" || list !== Array.isArray(r.data)) throw invalid()
  const items = Array.isArray(r.data) ? r.data : [r.data]
  if (items.some((x) => !x || typeof x !== "object" || (fields[key] && !(fields[key] in x)))) throw invalid()
  if (key === "perspectives") {
    const data = items[0] as S["Perspectives"]
    if (!["IND", "USA"].includes(data.country) || !data.assumptions || !data.series) throw invalid()
    const grids = [data.industry, data.per_person]
    if (data.budget !== null) grids.push(data.budget?.months)
    if (data.debt !== null) grids.push(data.debt?.years)
    for (const grid of grids) {
      if (
        !Array.isArray(grid) ||
        grid.some(
          (row, i) =>
            !/^\d{4}-\d\d-01$/.test(row?.period) ||
            (i && row.period <= grid[i - 1].period) ||
            [row.first, row.second].some((v) => v !== null && !Number.isFinite(v)),
        )
      )
        throw invalid()
    }
    if (
      (data.budget && data.budget.months.length !== data.assumptions.years * 12 + 1) ||
      (data.debt && data.debt.years.length !== 6)
    )
      throw invalid()
  }
  if (
    key === "status" &&
    (!/^\d{4}-\d\d-\d\d$/.test(items[0].review_day) ||
      !Array.isArray(items[0].unavailable) ||
      !Array.isArray(items[0].degraded))
  )
    throw invalid()
  if (key === "series" && items.some((x) => typeof x.definition?.series_id !== "string")) throw invalid()
  if (
    (key === "forecasts" || key === "nowcasts") &&
    items.some((x) => !Number.isFinite(x.result?.point) || !x.result.cutoff)
  )
    throw invalid()
  if (
    key === "simulation" &&
    (!Array.isArray(items[0].steps) ||
      !items[0].steps.length ||
      items[0].steps.some((x: S["Step"]) => !Number.isFinite(x?.delta_pp?.point)))
  )
    throw invalid()
  if (
    key === "scenarios" &&
    ["funds", "payroll"].some(
      (k) => !Number.isFinite(items[0][k]?.low_pp) || !Number.isFinite(items[0][k]?.high_pp),
    )
  )
    throw invalid()
  if (
    key === "inflation/purchasing-power" &&
    (!Array.isArray(items[0].months) ||
      !items[0].months.length ||
      items[0].months.some(
        (m: S["PowerMonth"]) =>
          !m?.period || (m.buying_power !== null && !(Number.isFinite(m.buying_power) && m.buying_power > 0)),
      ))
  )
    throw invalid()
  if (
    key === "observations" &&
    (!Array.isArray(items[0].rows) ||
      !items[0].context?.definition ||
      items[0].rows.some(
        (x: S["Reading"]) =>
          !x?.period_start ||
          !(
            x.value === null ||
            (typeof x.value === "string" && x.value.trim() !== "" && Number.isFinite(Number(x.value)))
          ),
      ))
  )
    throw invalid()
  return r
}
export function params(q: Params = {}) {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(q))
    if (v !== undefined) for (const value of Array.isArray(v) ? v : [v]) search.append(k, String(value))
  return search.toString()
}
const cache = new Map<string, { at: number; value: unknown }>()
let snapshot: string | undefined
let generation: string | null = null
let revision = 0
export function clearCache() {
  revision++
  snapshot = undefined
  generation = null
  cache.clear()
}
async function call<T>(path: Endpoint, q: Params, signal: AbortSignal, spec?: S["Spec"]) {
  const requestRevision = revision
  const url = "/research/" + path + "?" + params(q)
  const hit = cache.get(url)
  if (hit && !spec && Date.now() - hit.at < 60000) return hit.value as Reply<T>
  const res = await fetch(url, {
    signal,
    cache: "no-store",
    ...(spec
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(spec),
        }
      : {}),
  })
  if (!res.ok)
    throw new Error(
      res.status === 503
        ? "Research service unavailable. Check the connection and retry."
        : res.status === 429
          ? "Scenario budget reached. Retry in a minute."
          : res.status === 409
            ? "Incompatible selection or snapshot. Refresh the workspace."
            : res.status === 422
              ? "Unsupported values or dates. Check the selected parameters."
              : "Research request failed (" + res.status + ").",
    )
  const result = validate<T>(spec ? "simulation" : path, await res.json())
  signal.throwIfAborted()
  if (requestRevision !== revision) throw new Error("Workspace refreshed. Retry this query.")
  if (res.headers.get("x-meridian-state") === "stale") result.status = "stale"
  const nextGeneration = res.headers.get("x-meridian-generation")
  if (snapshot && (result.snapshot_id !== snapshot || (generation && generation !== nextGeneration))) {
    cache.clear()
    throw new Error("The data snapshot or model artifacts changed. Use Reload snapshot.")
  }
  snapshot = result.snapshot_id
  generation = nextGeneration
  if (!spec && path !== "status" && result.status !== "stale") {
    if (cache.size >= 120) cache.delete(cache.keys().next().value!)
    cache.set(url, { at: Date.now(), value: result })
  }
  return result
}
export function api<K extends Endpoint>(path: K, q: Params, signal: AbortSignal) {
  return call<Contract[K]>(path, q, signal)
}
export function simulate(spec: S["Spec"], signal: AbortSignal) {
  return call<S["Simulation"]>("scenarios", {}, signal, spec)
}
export function required<T>(r: Reply<T>): T {
  if (r.data == null || r.status === "unsupported" || r.status === "error")
    throw new Unavailable(r.warnings.join(" ") || "No approved result for this selection.")
  return r.data
}
export async function request<K extends Endpoint>(path: K, q: Params, signal: AbortSignal) {
  return required(await api(path, q, signal))
}

export function retryRequestCache() {
  cache.clear()
}
export async function all<K extends "series" | "models" | "quality" | "backtests" | "revisions">(
  key: K,
  q: Params,
  signal: AbortSignal,
) {
  const rows: Contract[K][number][] = []
  let offset: number | null = 0
  while (offset !== null) {
    const page: Reply<Contract[K]> = await api(key, { ...q, limit: 200, offset }, signal)
    rows.push(...required(page))
    if (page.next_offset !== null && (page.next_offset <= offset || page.next_offset > 2000))
      throw new Error("Please narrow the selection.")
    offset = page.next_offset
  }
  return rows
}
export async function series(id: string, signal: AbortSignal, q: Params = {}) {
  const options = {
    country: id.split(".")[1],
    series_id: id,
    limit: 200,
    ...q,
  }
  const data = await request("observations", options, signal)
  let offset = data.next_offset
  const rows = [...data.rows]
  while (offset != null) {
    if (offset >= 2000) throw new Error("This range exceeds 2,000 chart rows. Choose a shorter window.")
    const next: S["Series"] = await request("observations", { ...options, offset }, signal)
    rows.push(...next.rows)
    if (next.next_offset != null && next.next_offset <= offset) throw new Error("Invalid page offset.")
    offset = next.next_offset
  }
  return { ...data, rows }
}

export async function downloadBrief(options: S["BriefRequest"], signal: AbortSignal) {
  const res = await fetch("/research/reports/brief", {
    method: "POST",
    signal,
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(options),
  })
  if (
    res.status === 409 ||
    res.headers.get("x-meridian-state") === "stale" ||
    (generation && res.headers.get("x-meridian-generation") !== generation)
  )
    throw new Error("The snapshot or model edition changed. Reload the dashboard before exporting.")
  if (res.status === 429) throw new Error("Another report or simulation is running. Retry shortly.")
  if (!res.ok || res.headers.get("content-type") !== "application/pdf")
    throw new Error("Report unavailable. Check the research service and try again.")
  const file = await res.blob()
  if ((await file.slice(0, 5).text()) !== "%PDF-") throw new Error("Incomplete report. Retry the download.")
  signal.throwIfAborted()
  const link = document.createElement("a")
  link.href = URL.createObjectURL(file)
  link.download =
    res.headers
      .get("content-disposition")
      ?.match(/filename="(Meridian-(?:USA|IND|both)(?:-[0-9-]+)?\.pdf)"/)?.[1] ?? "Meridian-research.pdf"
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
}
