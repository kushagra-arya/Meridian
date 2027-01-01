import { readFileSync } from "node:fs"
import { it, expect } from "vitest"

const css = readFileSync("src/app/themes.css", "utf8")

function luminance(hex: string) {
  const rgb = hex
    .match(/../g)!
    .map((h) => parseInt(h, 16) / 255)
    .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
  return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722
}
for (const theme of ["light", "dark"]) {
  const tokens = css.split('[data-theme="' + theme + '"] {')[1].split("}")[0]
  const values = Object.fromEntries(
    [...tokens.matchAll(/--([a-z\d-]+): #([0-9a-f]{6});/g)].map(([, key, val]) => [
      key,
      luminance(val) + 0.05,
    ]),
  )
  function contrast(a: string, b: string, threshold = 4.5) {
    const ratio = Math.max(values[a] / values[b], values[b] / values[a])
    expect(ratio, theme + " " + a + " on " + b).toBeGreaterThanOrEqual(threshold)
  }
  it(theme + " text, active controls, warnings and both ends of the heatmap remain legible", () => {
    for (const bg of ["canvas", "nav", "panel", "surface", "inset", "bar"]) {
      for (const ink of ["ink", "text", "sub", "muted", "accent"]) contrast(ink, bg)
    }
    for (const color of ["up", "down", "amber"]) contrast(color, "panel")
    for (const k of ["warn", "info"]) contrast(k + "-ink", k + "-bg")
    contrast("action-ink", "action")
    contrast("active-text", "active")
    contrast("heat-text", "heat-to")
    contrast("heat-text", "heat-from")
  })
  it(theme + " chart series and endpoint labels contrast with their background", () => {
    for (let i = 1; i <= 10; i++) contrast("series-" + i, "panel", 3)
    for (let i = 1; i <= 2; i++) contrast("chart-label", "series-" + i)
    for (let i = 1; i <= 4; i++) contrast("series-" + i, "inset")
  })
}
