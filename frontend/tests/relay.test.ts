import { NextRequest } from "next/server"
import { afterEach, expect, it, vi } from "vitest"
import { GET, POST } from "../src/app/research/[...path]/route"

const frontend = "https://meridian-test.onrender.com"
const backend = "http://meridian-api-test:10000"

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

it("relays hosted requests to the configured private API", async () => {
  vi.stubEnv("RENDER_EXTERNAL_URL", frontend)
  vi.stubEnv("MERIDIAN_API_URL", backend)
  const fetchUpstream = vi.fn(async () => Response.json({ status: "ready" }))
  vi.stubGlobal("fetch", fetchUpstream)
  const request = new NextRequest(frontend + "/research/status", {
    headers: { host: new URL(frontend).host },
  })

  const response = await GET(request, { params: Promise.resolve({ path: ["status"] }) })

  expect(response.status).toBe(200)
  expect(fetchUpstream).toHaveBeenCalledWith(
    new URL(backend + "/api/v1/status"),
    expect.objectContaining({ method: "GET", redirect: "error" }),
  )
})

it("rejects a hosted POST from another origin before calling the API", async () => {
  vi.stubEnv("RENDER_EXTERNAL_URL", frontend)
  vi.stubEnv("MERIDIAN_API_URL", backend)
  const fetchUpstream = vi.fn()
  vi.stubGlobal("fetch", fetchUpstream)
  const request = new NextRequest(frontend + "/research/scenarios", {
    method: "POST",
    headers: {
      host: new URL(frontend).host,
      origin: "https://other.example",
      "content-type": "application/json",
      "content-length": "2",
    },
    body: "{}",
  })

  const response = await POST(request, { params: Promise.resolve({ path: ["scenarios"] }) })

  expect(response.status).toBe(403)
  expect(fetchUpstream).not.toHaveBeenCalled()
})

it("sends only the server token to a protected HTTPS API", async () => {
  vi.stubEnv("RENDER_EXTERNAL_URL", frontend)
  vi.stubEnv("MERIDIAN_API_URL", "https://api.example")
  vi.stubEnv("MERIDIAN_API_TOKEN", "server-test-token")
  const fetchUpstream = vi.fn(async (_url: URL, options: RequestInit) => {
    expect(new Headers(options.headers).get("authorization")).toBe("Bearer server-test-token")
    expect(options.redirect).toBe("error")
    return Response.json({ status: "ready" })
  })
  vi.stubGlobal("fetch", fetchUpstream)
  const request = new NextRequest(frontend + "/research/status", {
    headers: { host: new URL(frontend).host, authorization: "Bearer browser-test-token" },
  })
  const context = { params: Promise.resolve({ path: ["status"] }) }

  const response = await GET(request, context)
  expect(fetchUpstream).toHaveBeenCalledOnce()
  expect(response.status).toBe(200)
  expect(response.headers.has("authorization")).toBe(false)

  vi.stubEnv("MERIDIAN_API_TOKEN", "")
  expect((await GET(request, context)).status).toBe(503)
  expect(fetchUpstream).toHaveBeenCalledOnce()
})
