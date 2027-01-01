import { fmt, period } from "./format"
export type Value = number | null
export type Trace = {
  name: string
  values: Value[]
  color?: string
  style?: "observed" | "forecast" | "projection" | "estimate" | "bar" | "point"
  fill?: boolean
  end?: boolean
}
export type Band = { name: string; bounds: ([number, number] | null)[]; color?: string }
export function chartLabel(date: string, freq: string, fiscal = false) {
  return freq === "label" ? date : period(date, freq, fiscal)
}
export function tableLabel(x: Value, unit: string) {
  return fmt(x, 2, unit === "%" ? "%" : " " + unit)
}
export function visibleKey(current: number, key: string, count: number) {
  if (key === "ArrowRight") return Math.min(count - 1, current + 1)
  if (key === "ArrowLeft") return Math.max(0, current - 1)
  if (key === "Home") return 0
  if (key === "End") return count - 1
  return current
}
