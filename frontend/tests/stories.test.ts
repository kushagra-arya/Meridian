import { it, expect } from "vitest"
import { explainSeries, rateReading, priceStory, pathStory } from "../src/lib/stories"
import { countries } from "../src/lib/format"

it("offers the two deep research economies", () => expect(countries).toEqual(["USA", "IND"]))
it("uses consecutive readings and never bridges a gap", () => {
  expect(rateReading([3, 2], "Growth")).toContain("fell from 3.00% to 2.00%")
  expect(rateReading([1, null, 4], "Growth")).toContain("previous reading is missing")
  expect(rateReading([1, null], "Growth")).not.toContain("1.00%")
  expect(rateReading([1, 1.001], "Growth")).toContain("stayed near")
})
it("explains price drops and unchanged baskets", () => {
  expect(priceStory(-1.25)).toContain("1.25% less")
  expect(priceStory(0)).toContain("the same")
  expect(priceStory(null)).not.toContain("0%")
})
it("separates levels, rates and time comparisons", () => {
  expect(explainSeries("real_gdp.yoy")).toContain("year earlier")
  expect(explainSeries("cpi_food.mom")).toContain("previous month")
  expect(explainSeries("treasury_2y.monthly_mean.change_pp")).toContain("percentage points")
  expect(explainSeries("real_gdp.qoq")).toContain("previous quarter")
  expect(explainSeries("trade_share", true)).toContain("same year")
})
it("describes small scenario differences without turning them into zero", () => {
  expect(pathStory(-0.001)).toContain("less than 0.01 percentage points below")
  expect(pathStory(0)).toContain("final gap")
})
