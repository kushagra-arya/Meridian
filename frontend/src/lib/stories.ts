import { fmt, pct, period } from "./format"

// Native levels and changes answer different questions. The suffix belongs to the registered series.
const meanings: Record<string, string> = {
  real_gdp: "GDP measures what the country produces, with price changes taken out.",
  real_gdp_growth:
    "This shows how much more or less the country produced than a year earlier, after removing price changes.",
  real_gdp_per_capita:
    "This divides price-adjusted output by population. It doesn’t show how income is shared.",
  real_gva: "This measures what businesses add to the economy after subtracting the inputs they buy.",
  real_pfce: "This tracks household spending after taking out price changes.",
  real_exports: "This tracks sales abroad after taking out price changes.",
  real_imports: "This tracks purchases from abroad after taking out price changes.",
  unemployment_ilo: "This estimates the share of the workforce looking for work without a job.",
  unemployment: "This is the share of the workforce without a job and looking for one.",
  trade_share: "This compares the value of imports plus exports with the size of the economy.",
  current_account_share:
    "This compares money earned abroad with money paid abroad, relative to the economy. Below zero means a shortfall.",
  general_gov_gross_debt: "This compares government debt with a year of economic output.",
  general_gov_net_lending:
    "Above zero means the government ran a surplus. Below zero means it spent more than it received.",
  life_expectancy_at_birth:
    "This shows how long a newborn would live on average if today’s death rates stayed the same.",
  population: "This is the number of people living in the country.",
  effective_funds: "This is the rate banks pay to borrow money from each other overnight.",
  repo_week_end: "This is the interest rate India’s central bank charges banks for short-term loans.",
  cpi_inflation:
    "This shows how quickly consumer prices changed over the year. Slower inflation can still mean higher prices.",
  cpi_headline: "This tracks the cost of a typical basket of goods and services.",
  cpi_sa: "This tracks consumer prices after removing usual seasonal patterns.",
  cpi_legacy_general: "This tracks consumer prices using India’s earlier basket of goods and services.",
  cpi_legacy_cfpi: "This tracks food prices using India’s earlier basket.",
  cpi_food: "This tracks what households pay for food.",
  cpi_energy: "This tracks the prices households pay for energy.",
  cpi_transport: "This tracks the cost of getting around.",
  cpi_housing_utilities: "This tracks housing and household utility costs.",
  industrial_production: "This tracks how much factories, mines and utilities produce.",
  iip_overall: "This tracks how much industry produces across sectors.",
  iip_manufacturing: "This tracks the volume of goods made in factories.",
  iip_mining: "This tracks how much the mining sector produces.",
  iip_legacy_mining: "This tracks mining output using India’s earlier index.",
  iip_water_waste: "This tracks production in water and waste services.",
  iip_electricity_gas: "This tracks production in electricity and gas services.",
  inr_neer_40:
    "This compares the rupee with a basket of trading partners’ currencies. A rise means a stronger rupee.",
  bank_credit: "This tracks the amount banks have lent.",
  scb_credit_growth: "This shows how quickly lending by banks is changing.",
  broad_money: "This tracks money in circulation and deposits in the banking system.",
  treasury_2y: "This tracks the yield on two-year US government debt.",
  treasury_10y: "This tracks the yield on ten-year US government debt.",
  wti_spot: "This tracks the price of a barrel of US crude oil.",
  merch_exports: "This tracks the value of goods sold abroad.",
  merch_imports: "This tracks the value of goods bought from abroad.",
  trade_balance_gs:
    "This shows exports minus imports. Below zero means the country bought more than it sold abroad.",
  retail_food_sales:
    "This tracks sales at retailers and food service businesses. Higher prices alone can lift sales.",
  nonfarm_payrolls: "This counts paid jobs outside farming. One person can hold more than one job.",
  leading_indicator: "This combines several early signs of changes in economic activity.",
}

export function explainSeries(indicator: string, comparison = false) {
  const [key, ...changes] = indicator.split(".")
  const intro = meanings[key] ?? "This tracks the selected measure in the units shown above."
  const how: Record<string, string> = {
    yoy: "Each point compares with the same period a year earlier.",
    mom: "Each point shows the percentage change since the previous month.",
    qoq: "Each point shows the percentage change since the previous quarter.",
    change_pp:
      "Each point shows how many percentage points the rate rose or fell since the previous reading.",
    monthly_mean: "Each point averages the daily readings for one month.",
  }
  return [
    intro,
    how[changes.at(-1) || ""] ??
      (comparison
        ? "Compare the same year where the dates match."
        : intro.split(". ").length > 1
          ? ""
          : "A gap means a reading was unavailable for that period."),
  ]
    .join(" ")
    .trim()
}

export function rateReading(values: (number | null)[], subject: string) {
  const current = values.at(-1),
    previous = values.at(-2)
  if (current == null) return "The last period has no complete reading."
  if (previous == null) return subject + " was " + pct(current) + ". The previous reading is missing."
  if (pct(previous) === pct(current)) return subject + " stayed near " + pct(current) + "."
  return (
    subject +
    (current > previous ? " rose" : " fell") +
    " from " +
    pct(previous) +
    " to " +
    pct(current) +
    "."
  )
}

export function priceStory(rate: number | null) {
  if (rate == null)
    return "The lines compare prices in each month with a year earlier. A gap means a change couldn’t be measured."
  if (rate === 0)
    return "The overall basket cost the same as a year earlier. Prices inside it can still move in different directions."
  const amount = Math.abs(rate) < 0.01 ? "less than 0.01%" : fmt(Math.abs(rate), 2, "%")
  return (
    "The overall basket cost " +
    amount +
    (rate > 0 ? " more" : " less") +
    " than a year earlier. Food or energy can move much faster than the average. When a line falls but stays above zero, prices are still higher than a year earlier."
  )
}

export function pathStory(delta: number) {
  const gap = Math.abs(delta)
  const change =
    gap < 0.00005
      ? "The final gap is smaller than 0.00005 percentage points."
      : "In the last quarter shown, growth is " +
        (gap < 0.01 ? "less than 0.01" : fmt(gap)) +
        " percentage points " +
        (delta > 0 ? "above" : "below") +
        " the baseline."
  return (
    change +
    " The baseline keeps the starting conditions steady. The other path shows how the model responds to your change, assuming the other inputs stay the same."
  )
}

export function readingStory(
  dates: string[],
  values: (number | null)[],
  freq: string,
  unit: string,
  fiscal = false,
) {
  const i = values.findLastIndex((v) => v != null)
  if (i < 0 || !dates[i]) return ""
  const format = (v: number | null) =>
    fmt(v, 2, unit.startsWith("%") ? "%" : unit === "pp" ? " pp" : " " + unit)
  const previous = i > 0 ? values[i - 1] : null
  return (
    " In " +
    period(dates[i], freq, fiscal) +
    ", the reading was " +
    format(values[i]) +
    (previous == null
      ? "."
      : ", compared with " + format(previous) + " in " + period(dates[i - 1], freq, fiscal) + ".")
  )
}

export function regimeStory(growth: number, prices: number) {
  const pace = (v: number) => (Math.abs(v) <= 0.1 ? "changed little" : v > 0 ? "picked up" : "slowed")
  return (
    "Growth " +
    pace(growth) +
    " and inflation " +
    pace(prices) +
    " compared with the previous two-quarter average. The colors track those changes over time. Even when growth slows, the economy can still be producing more than a year ago."
  )
}
