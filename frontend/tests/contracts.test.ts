import { afterEach, describe, it, expect, vi } from "vitest"
import { api, all, validate, params, clearCache, required } from "../src/lib/api"
import { period, fmt, pp, num, axisDates, quarterEnd, shift, seriesGrid } from "../src/lib/format"
import { chartLabel, visibleKey, tableLabel } from "../src/lib/chart-data"
import type { S } from "../src/lib/api"
import schema from "../../docs/openapi.json"

// Synthetic protocol fragments for schema and failure tests only.
const reply = (data: unknown, props = {}) => ({
  data,
  status: "ready",
  schema_version: 1,
  snapshot_id: "a".repeat(64),
  warnings: [],
  next_offset: null,
  total: null,
  ...props,
})
const mock = (data: unknown) => new Response(JSON.stringify(data), { status: 200 })
afterEach(() => {
  vi.unstubAllGlobals()
  clearCache()
})
describe("display values", () => {
  it("preserves empty weeks and never connects distant RBI releases", () => {
    expect(axisDates("2026-09-23", "2026-10-14", "W")).toEqual([
      "2026-09-23",
      "2026-09-30",
      "2026-10-07",
      "2026-10-14",
    ])
    expect(axisDates("2026-09-23", "2026-10-21", "fortnightly")).toEqual([
      "2026-09-23",
      "2026-10-07",
      "2026-10-21",
    ])
  })
  it("keeps nulls and invalid readings distinct from zero", () => {
    for (const v of [null, undefined, "", false, Infinity, NaN, "bad"]) expect(num(v)).toBeNull()
    expect(fmt(null)).toBe("—")
    expect(fmt("0")).toBe("0.00")
    expect(pp(-0.25)).toBe("−0.25 pp")
  })
  it("labels fiscal quarters using the fiscal starting year", () => {
    expect(period("2026-01-01", "Q", true)).toBe("FY2025–26 Q4")
    expect(period("2026-07-01", "Q", true)).toBe("FY2026–27 Q2")
    expect(period("2026-07-01", "Q")).toBe("Q3 2026")
    expect(period("2026-04-01", "A", true)).toBe("FY2026–27")
  })
  it("handles closing months, rolling dates and annual axes", () => {
    expect(quarterEnd("2026-12-27", 1)).toBe("2027-03-31")
    expect(shift("2024-02-29", 12)).toBe("2025-02-01")
    expect(axisDates("2023-01-01", "2025-01-01", "A")).toEqual(["2023-01-01", "2024-01-01", "2025-01-01"])
  })
  it("uses precise chart labels", () => {
    expect(chartLabel("2026-10-01", "M")).toBe("Oct 2026")
    expect(chartLabel("Energy", "label")).toBe("Energy")
    expect(tableLabel(1.2, "%")).toBe("1.20%")
  })
  it("leaves absent and partial months empty", () => {
    const s = {
      context: { definition: { frequency: "M" } },
      rows: [
        { period_start: "2025-09-01", value: "2" },
        { period_start: "2025-11-01", value: "3" },
        { period_start: "2025-12-01", value: "1", is_partial: true },
      ],
    } as S["Series"]
    expect(seriesGrid(s).values).toEqual([2, null, 3, null])
  })
  it("supports previous, next, home and end for keyboard data inspection", () => {
    expect(visibleKey(1, "ArrowLeft", 3)).toBe(0)
    expect(visibleKey(2, "ArrowRight", 3)).toBe(2)
    expect(visibleKey(1, "Home", 3)).toBe(0)
    expect(visibleKey(0, "End", 3)).toBe(2)
  })
})
describe("API contract", () => {
  it("has an upstream route for each workspace operation", () => {
    for (const resource of [
      "series",
      "status",
      "sources",
      "observations",
      "regimes",
      "inflation/decomposition",
      "breaks",
      "forecasts",
      "nowcasts",
      "overview",
      "comparisons",
      "outlooks",
      "models",
      "runs",
      "revisions",
      "backtests",
      "backtests/compare",
      "quality",
      "scenarios",
    ]) {
      expect(schema.paths).toHaveProperty("/api/v1/" + resource)
    }
    expect(schema.paths["/api/v1/scenarios"].post.requestBody).toBeDefined()
  })
  it("rejects invalid payloads and non-numeric forecasts", () => {
    for (const value of [
      undefined,
      {},
      reply([], { schema_version: 2 }),
      reply([{ result: { point: "not a number" } }]),
    ])
      expect(() => validate("forecasts", value)).toThrow()
    expect(() =>
      validate(
        "observations",
        reply({ rows: [{ period_start: "2026-01-01", value: "." }], context: { definition: {} } }),
      ),
    ).toThrow()
  })
  it("surfaces unsupported modules without values", () => {
    const data = validate(
      "regimes",
      reply(null, { status: "unsupported", warnings: ["unsupported economy"] }),
    )
    expect(data.data).toBeNull()
    expect(() => required(data)).toThrow(/unsupported economy/)
  })
  it("uses escaped query strings and explicit country arrays", () => {
    expect(params({ countries: ["USA", "IND"], series_id: "a & b", offset: 0, as_of: undefined })).toBe(
      "countries=USA&countries=IND&series_id=a+%26+b&offset=0",
    )
  })
  it("passes cancellation and caches exact parameters", async () => {
    const f = vi
      .fn()
      .mockResolvedValueOnce(mock(reply([])))
      .mockResolvedValueOnce(mock(reply([])))
    vi.stubGlobal("fetch", f)
    const signal = new AbortController().signal
    await api("runs", { limit: 1 }, signal)
    await api("runs", { limit: 1 }, signal)
    await api("runs", { limit: 2 }, signal)
    expect(f).toHaveBeenCalledTimes(2)
    expect(f.mock.calls[0][1].signal).toBe(signal)
  })
  it("rejects snapshot changes without combining responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(mock(reply([])))
        .mockResolvedValueOnce(mock(reply([], { snapshot_id: "b".repeat(64) }))),
    )
    const signal = new AbortController().signal
    await api("countries", {}, signal)
    await expect(api("sources", {}, signal)).rejects.toThrow(/snapshot or model artifacts changed/)
  })
  it("rejects revised model generations on the same warehouse snapshot until reload", async () => {
    const withGeneration = (value: string) =>
      new Response(JSON.stringify(reply([])), { headers: { "X-Meridian-Generation": value } })
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(withGeneration("gen-a"))
        .mockResolvedValueOnce(withGeneration("gen-b"))
        .mockResolvedValueOnce(withGeneration("gen-b")),
    )
    const signal = new AbortController().signal
    await api("forecasts", {}, signal)
    await expect(api("models", {}, signal)).rejects.toThrow(/model artifacts changed/)
    clearCache()
    await expect(api("forecasts", {}, signal)).resolves.toMatchObject({ data: [] })
  })
  it("does not accept non-advancing pages", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(mock(reply([], { next_offset: 0 }))))
    await expect(all("models", {}, new AbortController().signal)).rejects.toThrow()
  })
  it("recognizes service and rate-limit errors", async () => {
    for (const code of [503, 429, 409, 422]) {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("private failure", { status: code })))
      await expect(api("status", {}, new AbortController().signal)).rejects.toThrow(
        /research service|Research service|budget|Incompatible|Unsupported/,
      )
    }
  })
})

it("rejects an empty scenario path before explaining its final gap", () => {
  expect(() => validate("simulation", reply({ steps: [] }))).toThrow()
})

it("rejects impossible purchasing power and preserves explicit gaps", () => {
  const read = (value: unknown) =>
    validate("inflation/purchasing-power", reply({ months: [{ period: "2026-01-01", buying_power: value }] }))
  expect(() => read(0)).toThrow()
  expect(() => read(null)).not.toThrow()
  expect(() => read(92.123)).not.toThrow()
})

it("validates perspective rows, preserving gaps and excluding unsorted observations", () => {
  const row = { period: "2025-01-01", first: 3, second: null }
  const panel = {
    country: "IND",
    assumptions: { years: 5 },
    series: {},
    industry: [row],
    per_person: [],
    debt: null,
    budget: null,
  }
  expect(() => validate("perspectives", reply(panel))).not.toThrow()
  for (const invalid of [
    { industry: [row, row] },
    { industry: [{ ...row, first: "NaN" }] },
    { country: "GBR" },
    { debt: { years: [] } },
  ])
    expect(() => validate("perspectives", reply({ ...panel, ...invalid }))).toThrow()
})
