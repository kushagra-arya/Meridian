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
