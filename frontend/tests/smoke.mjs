// Real integration checks. Requires the local production frontend and its approved FastAPI archive.
import { chromium } from "playwright-core"
import assert from "node:assert/strict"
import { mkdir } from "node:fs/promises"
const base = process.env.MERIDIAN_TEST_URL || "http://127.0.0.1:3140"
const browser = await chromium.launch({
  headless: true,
  channel: process.env.MERIDIAN_TEST_BROWSER || "chrome",
})
const problems = []
const pages = [
  "overview",
  "explorer",
  "compare",
  "perspectives",
  "nowcasting",
  "forecasts",
  "inflation",
  "regimes",
  "scenarios",
  "models",
  "observatory",
]
const p = await browser.newPage({ reducedMotion: "reduce" })
p.setDefaultTimeout(9000)
p.on("pageerror", (e) => problems.push("page: " + e.message))
p.on("response", (r) => {
  if (r.status() >= 400 && r.url().startsWith(base + "/research"))
    problems.push(r.status() + " " + r.url().slice(0, 110))
})
const button = (name) => p.getByRole("button", { name, exact: true })
const select = (name) => p.getByRole("combobox", { name, exact: true })
async function settle() {
  await p.locator("h1").first().waitFor()
  await p.locator(".skeleton").first().waitFor({ state: "detached" })
  await p.evaluate(() => document.fonts.ready)
  await p.waitForTimeout(180)
  assert.equal(
    await p
      .locator("body")
      .getByText(/Unable to load data|failed to load|Research view unavailable/i)
      .count(),
    0,
  )
}
async function load(page, country = "USA") {
  await p.goto(base + "/?view=" + page + "&country=" + country, {
    waitUntil: "networkidle",
  })
  await settle()
}
async function snap(name) {
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  assert.ok(overflow <= 1, name + " exceeds viewport by " + overflow + "px")
  await p.screenshot({ path: "test-results/" + name + ".png", fullPage: true })
}
try {
  await mkdir("test-results", { recursive: true })
  await p.emulateMedia({ colorScheme: "dark" })
  await p.goto(base)
  await p.locator(".pulse a").first().waitFor()
  assert.equal(await p.locator(".pulse a").count(), 4)
  for (const width of [320, 740, 930, 1024, 1100, 1440]) {
    await p.setViewportSize({ width, height: 900 })
    assert.equal(
      await p.evaluate(() => document.documentElement.scrollWidth - innerWidth),
      0,
      "Landing at " + width,
    )
  }
  await p.getByRole("link", { name: "Open dashboard" }).first().click()
  await p.waitForURL("**/dashboard")
  await settle()
  const currentTheme = () => p.locator("html").getAttribute("data-theme")
  assert.equal(await currentTheme(), "dark")
  await p.emulateMedia({ colorScheme: "light" })
  await p.waitForSelector('html[data-theme="light"]')
  await button("10Y").click()
  await button("CPI inflation YoY").click()
  const before = await p.locator(".kpis").innerText()
  await button("Dark mode").click()
  assert.equal(await currentTheme(), "dark")
  assert.equal(await button("10Y").getAttribute("aria-pressed"), "true")
  assert.equal(await button("CPI inflation YoY").getAttribute("aria-pressed"), "false")
  assert.equal(await p.locator(".kpis").innerText(), before)
  await load("explorer")
  const plot = p.locator(".canvas").first()
  const ticks = () => plot.locator("svg text").allTextContents()
  const allTicks = await ticks()
  const rect = await plot.boundingBox()
  await p.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2)
  await p.keyboard.down("Control")
  for (let i = 0; i < 6; i++) {
    await p.mouse.wheel(0, -90)
    await p.waitForTimeout(60)
  }
  await p.keyboard.up("Control")
  await p.mouse.move(0, 0)
  await p.waitForTimeout(200)
  const zoomed = await ticks()
  assert.notDeepEqual(zoomed, allTicks)
  await button("Light mode").click()
  await p.waitForTimeout(350)
  assert.deepEqual(await ticks(), zoomed)
  for (const theme of ["dark", "light"]) {
    await button(theme === "light" ? "Light mode" : "Dark mode").click()
    // Reload against the opposite OS preference to check the explicit choice.
    await p.emulateMedia({ colorScheme: theme === "light" ? "dark" : "light" })
    for (const [width, height] of [
      [1366, 768],
      [390, 844],
    ]) {
      await p.setViewportSize({ width, height })
      await p.goto(base, { waitUntil: "networkidle" })
      await p.locator(".pulse a").first().waitFor()
      await p.locator("#methods summary").first().click()
      await snap("landing-" + width + "-" + theme)
      await p.locator(".city-grid a").last().click()
      await settle()
      assert.equal(await select("Economy").inputValue(), "IND")
      for (const page of pages) {
        await load(page)
        assert.equal(await currentTheme(), theme)
        assert.doesNotMatch(await p.locator("body").innerText(), /\blocal\b|partial coverage/i, page)
        assert.equal(await p.locator(".rightbar .theme-switch + .report-trigger").count(), 1)
        assert.equal(await p.locator(".topbar .helpbutton,.topbar .health").count(), 0)
        if (page === "scenarios") {
          await button("Run scenario").click()
          await p.getByRole("table", { name: "Simulated trajectories" }).waitFor()
        }
        if (page === "nowcasting") {
          assert.equal(await p.getByText(/ALFRED vintage reconstruction/).count(), 0)
        }
        if (page === "forecasts") {
          assert.equal(
            await p.locator("summary").filter({ hasText: "How the forecast was tested" }).count(),
            0,
          )
        }
        if (page !== "observatory") {
          await p.locator(".canvas svg").first().waitFor()
          assert.equal(
            await p.locator(".canvas").count(),
            await p.locator(".chart > .story").count(),
            page + " chart explanations",
          )
          if (page === "overview") {
            const stroke = await p.evaluate(() =>
              getComputedStyle(document.documentElement).getPropertyValue("--series-1").trim(),
            )
            assert.ok((await p.locator('.canvas svg path[stroke="' + stroke + '"]').count()) > 0)
          }
        }
        await snap(page + "-" + width + "-" + theme)
      }
      console.log("Layout checks passed for all eleven screens at " + width + "px in " + theme + " mode")
    }
  }
  await load("overview")
  await button("Open navigation").click()
  await p.getByRole("dialog").getByText("Country Explorer").click()
  await p.getByRole("heading", { name: "Country Explorer", exact: true }).waitFor()
  await p.setViewportSize({ width: 1440, height: 900 })
  await load("overview")
  await button("Collapse navigation").click()
  await button("Expand navigation").click()
  await p.keyboard.press("Control+k")
  await p.getByRole("dialog").waitFor()
  assert.equal(await p.evaluate(() => document.activeElement.getAttribute("aria-label")), "Search terms")
  await p.keyboard.type("india")
  await p.keyboard.press("Enter")
  await p.waitForURL("**/*country=IND")
  await settle()
  assert.equal(await select("Economy").inputValue(), "IND")
  await load("overview", "IND")
  await snap("india-overview")
  await load("overview")
  await button("10Y").click()
  await button("Expand Economic overview").click()
  await p.getByRole("dialog").locator(".canvas svg").waitFor()
  await p.keyboard.press("Escape")
  await button("View data for Economic overview").click()
  await p.getByRole("dialog").getByRole("table").waitFor()
  await p.keyboard.press("Escape")
  await load("explorer")
  await p.getByRole("heading", { name: "Series definition" }).waitFor()
  assert.equal(await p.getByRole("link", { name: "Provider reference" }).count(), 0)
  await load("explorer", "IND")
  await p.getByRole("heading", { name: "Series definition" }).waitFor()
  assert.equal(await p.getByRole("link", { name: "Provider reference" }).count(), 0)
  await load("explorer")
  await select("Frequency").selectOption("M")
  await settle()
  await p.getByLabel("Information cutoff").fill("2020-01-01")
  await settle()
  await load("compare")
  await select("Comparison indicator").selectOption("general_gov_gross_debt")
  await settle()
  await p.waitForFunction(() => document.querySelectorAll(".canvas").length === 2)
  await load("perspectives")
  const pay = p.getByRole("slider", { name: "Annual pay change" })
  await pay.press("ArrowRight")
  await p.getByText("4.25%", { exact: true }).first().waitFor()
  await p.locator(".lens-body[aria-busy=false]").waitFor()
  await button("Money left").click()
  await button("Industry").click()
  await button("Gap").click()
  await p.getByText("Industry minus GDP growth", { exact: true }).waitFor()
  await select("Economy").selectOption("IND")
  await p.getByText("7.13%", { exact: true }).first().waitFor()
  await button("Per person").click()
  await p.getByText("6.87%", { exact: true }).first().waitFor()
  await button("Public debt").click()
  await p.getByText(/Older reporting period/).waitFor()
  await p.getByRole("slider", { name: "Balance adjustment" }).press("ArrowRight")
  await p.locator(".lens-body[aria-busy=false]").waitFor()
  await button("Difference").click()
  await p.getByText("Adjusted minus original", { exact: true }).waitFor()
  await button("Households").click()
  assert.equal(await pay.inputValue(), "4")
  await select("Economy").selectOption("USA")
  await p.getByText("4.25%", { exact: true }).first().waitFor()
  assert.equal(await pay.inputValue(), "4.25")
  await button("Reset").click()
  await p.locator(".lens-body[aria-busy=false]").waitFor()
  assert.equal(await pay.inputValue(), "4")
  await load("nowcasting", "IND")
  await p.getByText(/GDP nowcast unavailable/).waitFor()
  await load("forecasts")
  await select("Forecast target").selectOption("usa_cpi")
  await p.getByText(/Forecast withheld/).waitFor()
  await load("forecasts", "IND")
  await button("6M").click()
  await p.getByText("Withheld", { exact: true }).first().waitFor()
  await load("inflation", "IND")
  await p.getByText(/Contributions unavailable/).waitFor()
  await p.getByText(/Published division rates from Jan 2026/).waitFor()
  await p.getByRole("button", { name: "View data for India monthly CPI history" }).click()
  await p.getByRole("dialog").getByRole("cell", { name: "8.640", exact: true }).waitFor()
  await p.keyboard.press("Escape")
  await select("CPI component").selectOption("07")
  await p.getByRole("button", { name: "View data for India monthly CPI history" }).click()
  await p.getByRole("dialog").getByRole("cell", { name: "5.980", exact: true }).waitFor()
  await p.keyboard.press("Escape")
  await p.getByRole("heading", { name: "What ₹100 can buy" }).waitFor()
  await p.getByText("₹79.51", { exact: true }).waitFor()
  await p.getByRole("group", { name: "Purchasing power window" }).getByText("1Y").click()
  await settle()
  await snap("india-inflation")
  await select("CPI component").selectOption("10")
  await p.getByText(/The MoSPI API reports 3.86% and the release table reports 4.28%/).waitFor()
  assert.deepEqual(await select("Economy").locator("option").allTextContents(), ["United States", "India"])
  await p.getByRole("link", { name: "Scenario Studio", exact: true }).click()
  await p.getByRole("button", { name: "Run scenario" }).waitFor()
  assert.equal(new URL(p.url()).searchParams.get("country"), "USA")
  await load("regimes")
  await p.locator("summary").filter({ hasText: "Historical regime intervals" }).click()
  await p.getByRole("table", { name: "Regime runs" }).waitFor()
  assert.equal(await p.getByRole("table", { name: "Mixture diagnostic" }).count(), 0)
  await p.locator("summary").filter({ hasText: "Mixture diagnostics" }).click()
  await p.getByRole("table", { name: "Mixture diagnostic" }).waitFor()
  const expanded = await p
    .locator(".regime-tables details[open]")
    .evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().toJSON()))
  assert.equal(expanded.length, 2)
  assert.equal(expanded[0].width, expanded[1].width)
  assert.ok(expanded[0].bottom < expanded[1].top)
  await button("Older").click()
  await p.getByText(/Page 2 of/).waitFor()
  await button("Newer").click()
  await select("Starting pattern").selectOption("near_threshold")
  assert.ok((await p.locator(".follow-row").count()) > 0)
  assert.equal(await p.locator("main .note.warn,main .note svg,main .story svg").count(), 0)
  await snap("regime-separated-tables")
  await load("scenarios")
  await select("Exposure").waitFor()
  assert.deepEqual(await select("Exposure").locator("option").allTextContents(), [
    "Effective federal funds rate",
    "Payroll growth YoY",
  ])
  await p.locator("input[type=number]").fill("10")
  assert.ok(await button("Run scenario").isDisabled())
  await select("Shock type").selectOption("path")
  assert.equal(await p.locator("input[type=number]").count(), 4)
  await load("scenarios")
  await button("Run scenario").click()
  await p.getByRole("table", { name: "Simulated trajectories" }).waitFor()
  for (const scope of ["USA", "IND", "both"]) {
    await button("Export PDF").click()
    await p.locator('input[value="' + scope + '"]').check()
    assert.equal(await p.locator(".brief-picker input[type=checkbox]").count(), scope === "IND" ? 0 : 1)
    if (scope === "both") await p.locator(".brief-picker input[type=checkbox]").uncheck()
    const transfer = p.waitForResponse((r) => r.url().endsWith("/research/reports/brief"), { timeout: 22000 })
    const download = p.waitForEvent("download", { timeout: 23000 }).catch(() => null)
    await button("Download PDF").click()
    const response = await transfer
    assert.equal(response.status(), 200, "Export " + scope + " status " + response.status())
    const doc = await download
    assert.ok(doc, "Expected a downloaded brief for " + scope)
    assert.equal(doc.suggestedFilename(), "Meridian-" + scope + ".pdf")
    assert.equal(await doc.failure(), null)
  }
  await load("models")
  await p.getByRole("heading", { name: "Matched backtest" }).waitFor()
  assert.equal(await p.locator("summary").filter({ hasText: "Evaluation method" }).count(), 0)
  await select("Study").selectOption("nowcastreal_gdp_yoy")
  await select("Horizon or stage").selectOption("Month 3")
  await settle()
  await p.getByText(/14 matched test origins/).waitFor()
  await load("observatory")
  await p.getByLabel("Filter series").fill("CPIAUCNS")
  await p.getByText("Headline CPI", { exact: true }).first().waitFor()
  assert.deepEqual(problems, [])
  console.log("Real API, keyboard, filtering, model states, chart and scenario checks passed.")
} finally {
  await browser.close()
}
