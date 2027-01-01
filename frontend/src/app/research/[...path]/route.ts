import { NextRequest } from "next/server"
export const dynamic = "force-dynamic"
const endpoints = new Set([
  "status",
  "countries",
  "indicators",
  "series",
  "observations",
  "overview",
  "perspectives",
  "comparisons",
  "outlooks",
  "nowcasts",
  "forecasts",
  "models",
  "models/detail",
  "backtests",
  "backtests/compare",
  "revisions",
  "regimes",
  "breaks",
  "inflation/decomposition",
  "inflation/history",
  "scenarios",
  "sources",
  "quality",
  "runs",
  "reports/brief",
  "inflation/purchasing-power",
])
const localHost = /^(localhost|127\.0\.0\.1)(:\d{1,5})?$/
type Context = { params: Promise<{ path: string[] }> }
function fail(status: number) {
  return Response.json({ status: "error", data: null }, { status })
}
async function relay(req: NextRequest, ctx: Context) {
  const host = req.headers.get("host")
  const publicOrigin = process.env.RENDER_EXTERNAL_URL
  const hosted = publicOrigin ? new URL(publicOrigin) : null
  const origin = hosted && host === hosted.host ? hosted.origin : null
  const local = host && localHost.test(host)
  if (!local && !origin) return fail(403)
  const path = (await ctx.params).path.join("/")
  if (!endpoints.has(path) || req.nextUrl.search.length > 2048) return fail(404)
  const post = req.method === "POST"
  if (
    post &&
    ((path !== "scenarios" && path !== "reports/brief") ||
      req.headers.get("origin") !== (origin ?? "http://" + host) ||
      !req.headers.get("content-type")?.startsWith("application/json") ||
      Number(req.headers.get("content-length") ?? Infinity) > 4096)
  )
    return fail(403)
  try {
    const url = new URL(process.env.MERIDIAN_API_URL || "http://127.0.0.1:8765")
    const protectedUpstream = url.protocol === "https:"
    const token = process.env.MERIDIAN_API_TOKEN
    if (
      !["http:", "https:"].includes(url.protocol) ||
      (!hosted && (url.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(url.hostname))) ||
      (protectedUpstream && !token) ||
      url.username ||
      url.password
    )
      return fail(503)
    url.pathname = "/api/v1/" + path
    url.search = req.nextUrl.search
    // A free HTTPS backend can take about a minute to wake after inactivity.
    const signal = AbortSignal.any([req.signal, AbortSignal.timeout(protectedUpstream ? 90000 : 20000)])
    const body = post ? await req.text() : undefined
    if (body !== undefined && Buffer.byteLength(body) > 4096) return fail(413)
    const upstreamHeaders = new Headers()
    if (protectedUpstream) upstreamHeaders.set("Authorization", "Bearer " + token)
    if (post) upstreamHeaders.set("Content-Type", "application/json")
    const res = await fetch(url, {
      method: req.method,
      redirect: "error",
      cache: "no-store",
      signal,
      headers: upstreamHeaders,
      body,
    })
    const headers = new Headers({ "cache-control": "private, no-store", "x-content-type-options": "nosniff" })
    for (const k of [
      "content-type",
      "content-disposition",
      "x-total-count",
      "x-meridian-state",
      "x-meridian-generation",
      "retry-after",
    ]) {
      const v = res.headers.get(k)
      if (v) headers.set(k, v)
    }
    return new Response(res.body, { status: res.status, headers })
  } catch {
    return fail(503)
  }
}
export { relay as GET, relay as POST }
