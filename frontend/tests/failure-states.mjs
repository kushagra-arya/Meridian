// TEST ONLY. Browser routes alter availability envelopes or block requests.
// All economic values and artifacts used by these cases come from the live local API.
import { chromium } from "playwright-core"
import assert from "node:assert/strict"

const base = process.env.MERIDIAN_TEST_URL || "http://127.0.0.1:3140"
const browser = await chromium.launch({
  headless: true,
  channel: process.env.MERIDIAN_TEST_BROWSER || "chrome",
})
let passed = 0

async function test(name, run, device = {}) {
  const context = await browser.newContext({
    reducedMotion: "reduce",
    ...device,
  })
  try {
    const page = await context.newPage()
    page.setDefaultTimeout(12000)
    await run(page)
    console.log("PASS " + name)
    passed++
  } finally {
    await context.close()
  }
}

try {
  await test("slow observations and real empty cutoff", async (page) => {
    await page.route("**/research/observations?*", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 650))
      await route.continue()
    })
    await page.goto(base + "/?view=explorer&country=USA")
    await page.getByRole("heading", { name: "Country Explorer" }).waitFor()
    await page.getByLabel("Loading research data").first().waitFor()
    await page.locator(".canvas svg").waitFor()
    await page.getByLabel("Information cutoff").fill("1999-01-01")
    await page.getByText("No eligible history").waitFor()
    assert.equal(await page.locator(".canvas svg").count(), 0)
  })

  await test("landing remains usable without economic data", async (page) => {
    await page.route("**/research/status?*", (route) => route.abort())
    await page.goto(base)
    await page.getByText(/Readings unavailable/).waitFor()
    assert.equal(await page.locator(".pulse b").count(), 0)
    assert.equal(await page.locator(".hero-links a").first().getAttribute("href"), "/dashboard")
  })
  await test("backend down and retry recovery", async (page) => {
    const down = (route) => route.fulfill({ status: 503, json: { status: "error", data: null } })
    await page.route("**/research/status?*", down)
    await page.goto(base + "/dashboard")
    await page.getByText(/Research service unavailable/).waitFor()
    assert.equal(await page.locator(".kpi").count(), 0)
    await page.unroute("**/research/status?*", down)
    await page.getByRole("button", { name: "Retry", exact: true }).click()
    await page.locator(".kpi").first().waitFor()
  })

  await test("failed update retains dated last-good output", async (page) => {
    await page.route("**/research/{status,forecasts}?*", async (route) => {
      const real = await route.fetch()
      const body = await real.json()
      body.status = "stale"
      if (Array.isArray(body.data)) body.warnings.push("Last successful outputs only.")
      else body.data.unavailable.push("last_good_snapshot_after_failed_reload")
      await route.fulfill({ response: real, json: body })
    })
    await page.goto(base + "/?view=forecasts")
    await page.getByText(/Showing the last verified snapshot/).waitFor()
    await page.getByText("Showing the last available forecast.", { exact: true }).waitFor()
    await page.getByRole("table", { name: "Issued projections" }).waitFor()
    assert.equal(await page.getByText(/Processed.*UTC/).count(), 1)
  })

  await test("registry generation change on same snapshot, then explicit reload", async (page) => {
    let update = false
    await page.route("**/research/**", async (route) => {
      const response = await route.fetch()
      const headers = response.headers()
      if (update && headers["x-meridian-generation"]) headers["x-meridian-generation"] = "b".repeat(64)
      await route.fulfill({ response, headers })
    })
    await page.goto(base + "/?view=forecasts")
    await page.getByRole("table", { name: "Issued projections" }).waitFor()
    update = true
    await page.getByLabel("Forecast target").selectOption("usa_unemployment")
    await page.getByText(/model artifacts changed. Use Reload snapshot/).waitFor()
    await page.getByRole("button", { name: "Reload snapshot", exact: true }).click()
    await page.getByRole("table", { name: "Issued projections" }).waitFor()
  })

  await test("pagination, range and scoped PDF export over the real relay", async (page) => {
    const url =
      base +
      "/research/observations?country=USA&series_id=fred.USA.cpi_headline&start=2025-01-01&end=2026-01-01&limit=2"
    const first = await (await page.request.get(url)).json()
    const second = await (await page.request.get(url + "&offset=" + first.next_offset)).json()
    assert.equal(first.data.rows.length, 2)
    assert.ok(first.data.rows[1].period_start < second.data.rows[0].period_start)
    assert.equal(first.snapshot_id, second.snapshot_id)
    assert.equal((await page.request.get(url.replace("limit=2", "limit=201"))).status(), 422)
    assert.equal((await page.request.get(base + "/research/exports/metrics?limit=2")).status(), 404)
    const status = await (await page.request.get(base + "/research/status")).json()
    const response = await page.request.post(base + "/research/reports/brief", {
      data: { scope: "IND", snapshot_id: status.snapshot_id, registry_id: status.data.registry_id },
      headers: { origin: base },
    })
    assert.equal(response.status(), 200)
    assert.equal(response.headers()["content-type"], "application/pdf")
    assert.equal(response.headers()["content-disposition"], 'attachment; filename="Meridian-IND.pdf"')
    assert.equal((await response.body()).subarray(0, 5).toString(), "%PDF-")
  })

  await test("malformed and out-of-origin scenario inputs", async (page) => {
    const path = base + "/research/scenarios"
    const result = await page.request.post(path, {
      data: {
        variable: "unknown",
        horizon: 99,
        marker: "ignore-this-validation-value",
      },
      headers: { origin: base },
    })
    assert.equal(result.status(), 422)
    assert.ok(!(await result.text()).includes("ignore-this-validation-value"))
    assert.equal(
      (
        await page.request.post(path, {
          data: {},
          headers: { origin: "http://example.invalid" },
        })
      ).status(),
      403,
    )
    assert.equal((await page.request.get(base + "/research/admin")).status(), 404)
  })

  await test(
    "touch navigation and horizontal table scrolling",
    async (page) => {
      await page.goto(base + "/dashboard")
      await page.getByRole("button", { name: "Open navigation" }).tap()
      await page.getByRole("dialog").getByRole("link", { name: "Data Observatory" }).tap()
      const table = page.getByRole("region", { name: "Coverage and QA" })
      await table.waitFor()
      await table.evaluate((el) => (el.scrollLeft = 600))
      assert.ok(await table.evaluate((el) => el.scrollLeft > 0))
      await page.getByRole("button", { name: "Dark mode" }).tap()
      assert.equal(await page.locator("html").getAttribute("data-theme"), "dark")
    },
    { hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } },
  )
  console.log(`${passed} integration edge cases passed`)
} finally {
  await browser.close()
}
