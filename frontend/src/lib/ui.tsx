"use client"
import { useEffect, useState, useRef, createContext, useContext, ReactNode, useId } from "react"
import { ArrowUpRight, ChevronDown, RefreshCw, Info, X, BookOpen } from "lucide-react"
import { S, request, errorText, Unavailable, retryRequestCache } from "./api"
import { countries, economies, period } from "./format"
export type Page =
  | "overview"
  | "perspectives"
  | "explorer"
  | "compare"
  | "nowcasting"
  | "forecasts"
  | "inflation"
  | "regimes"
  | "scenarios"
  | "models"
  | "observatory"
export const Workspace = createContext<{
  page: Page
  country: string
  setCountry: (c: string) => void
  go: (page: Page, country?: string, id?: string) => void
  health?: S["Health"]
  id?: string
  retry: () => void
  help: () => void
  examples?: Record<string, S["Assumptions"]>
  rememberExample?: (settings: S["Assumptions"]) => void
  rememberScenario?: (spec: S["Spec"]) => void
  tick: number
}>(null!)
export const useWork = () => useContext(Workspace)
export function useQuery<T>(key: string | null, task: (signal: AbortSignal) => Promise<T>) {
  const w = useWork()
  const [ver, setVer] = useState(0)
  const [state, set] = useState<{
    key: string
    data?: T
    error?: string
    empty?: boolean
  }>({ key: "" })
  const id = JSON.stringify([key, w?.tick, ver])
  useEffect(() => {
    if (key === null) return
    const ctrl = new AbortController()
    task(ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) set({ key: id, data })
      })
      .catch((e) => {
        if (!ctrl.signal.aborted)
          set({
            key: id,
            error: errorText(e),
            empty: e instanceof Unavailable,
          })
      })
    return () => ctrl.abort()
  }, [id])
  const current: Partial<typeof state> = state.key === id ? state : {}
  return {
    ...current,
    loading: key !== null && state.key !== id,
    retry: () => {
      retryRequestCache()
      setVer((v) => v + 1)
    },
  }
}
export function Wait({
  q,
  children,
  height = 210,
}: {
  q: { loading: boolean; error?: string; empty?: boolean; retry: () => void }
  children?: ReactNode
  height?: number
}) {
  if (q.loading)
    return (
      <div
        className="skeleton"
        style={{ minHeight: height }}
        role="status"
        aria-label="Loading research data"
      >
        <i />
        <i />
        <i />
      </div>
    )
  if (q.error)
    return (
      <Empty title={q.empty ? "Unavailable" : "Unable to load data"} text={q.error}>
        {!q.empty && (
          <button className="control" onClick={q.retry}>
            <RefreshCw /> Retry
          </button>
        )}
      </Empty>
    )
  return <>{children}</>
}
export function Empty({
  title = "No available observations",
  text,
  children,
}: {
  title?: string
  text?: string
  children?: ReactNode
}) {
  return (
    <div className="empty" role="status">
      <Info />
      <strong>{title}</strong>
      {text && <span>{text}</span>}
      {children}
    </div>
  )
}
export function Note({ children, warn = false }: { children: ReactNode; warn?: boolean }) {
  return (
    <div className="note" role={warn ? "status" : undefined}>
      {children}
    </div>
  )
}
export function Seg({
  options,
  value,
  onChange,
  label,
}: {
  options: readonly string[]
  value: string
  onChange: (s: string) => void
  label: string
}) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {options.map((x) => (
        <button type="button" key={x} onClick={() => onChange(x)} aria-pressed={value === x}>
          {x}
        </button>
      ))}
    </div>
  )
}
export function Flag({ country }: { country: string }) {
  return <span aria-hidden="true" className={"flag flag-" + country} />
}
export function Select({
  label,
  value,
  onChange,
  options,
  flag,
  blocked = [],
  disabled = false,
}: {
  label: string
  value: string
  onChange: (s: string) => void
  options: Record<string, string>
  flag?: boolean
  blocked?: string[]
  disabled?: boolean
}) {
  return (
    <label className={"select " + (flag ? "country" : "")}>
      {flag && <Flag country={value} />}
      <select aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {Object.entries(options).map(([k, v]) => (
          <option value={k} key={k} disabled={blocked.includes(k)}>
            {v}
          </option>
        ))}
      </select>
      <ChevronDown />
    </label>
  )
}
export function Country({ scope = countries }: { scope?: string[] }) {
  const w = useWork()
  if (scope.length === 1 && scope[0] === w.country)
    return (
      <span className="flag-label">
        <Flag country={w.country} />
        {economies[w.country]}
      </span>
    )
  return (
    <Select
      flag
      label="Economy"
      value={w.country}
      onChange={w.setCountry}
      blocked={scope.includes(w.country) ? [] : [w.country]}
      options={Object.fromEntries(
        (scope.includes(w.country) ? scope : [w.country, ...scope]).map((c) => [c, economies[c]]),
      )}
    />
  )
}
export function Header({
  title,
  children,
  subtitle,
}: {
  title: string
  children?: ReactNode
  subtitle?: string
}) {
  const { page } = useWork()
  const section = ["overview", "explorer", "compare"].includes(page)
    ? "Workspace"
    : ["models", "observatory"].includes(page)
      ? "Validation"
      : "Research"
  return (
    <div className="pagehead">
      <div>
        <div className="rubric">{section}</div>
        <h1>{title}</h1>
        {subtitle && <div className="sub">{subtitle}</div>}
      </div>
      <div className="toolbar">{children}</div>
    </div>
  )
}
export function Section({
  title,
  sub,
  actions,
  children,
  className = "",
}: {
  title: ReactNode
  sub?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={"panel " + className}>
      <div className="panelhead">
        <div>
          <h2>{title}</h2>
          {sub && <div className="sub">{sub}</div>}
        </div>
        {actions && <div className="toolbar">{actions}</div>}
      </div>
      {children}
    </section>
  )
}
export function LinkTo({ page, children }: { page: Page; children?: ReactNode }) {
  const { go } = useWork()
  return (
    <button className="textlink" aria-label={children ? undefined : "Open " + page} onClick={() => go(page)}>
      {children}
      <ArrowUpRight />
    </button>
  )
}
export function Status({ value }: { value?: string | null }) {
  const v = value ?? "missing"
  return <span className={"status " + v}>{v.replaceAll("_", " ")}</span>
}
export function Table({
  headers,
  rows,
  caption,
  left = 1,
}: {
  headers: string[]
  rows: ReactNode[][]
  caption: string
  left?: number
}) {
  if (!rows.length) return <Empty title="No matching records" />
  return (
    <div
      className={"table-scroll" + (rows.length <= 12 ? " compact-table" : "")}
      tabIndex={0}
      role="region"
      aria-label={caption}
    >
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {headers.map((h, i) => (
              <th className={i < left ? "left" : ""} key={i}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, j) => (
            <tr key={j}>
              {row.map((v, i) => (
                <td key={i} className={i < left ? "left" : ""}>
                  {v ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
export function Stats({ items }: { items: [string, ReactNode, ReactNode?][] }) {
  return (
    <div className="statline">
      {items.map(([name, value, detail]) => (
        <div key={name}>
          <span>{name}</span>
          <strong>{value}</strong>
          {detail && <small>{detail}</small>}
        </div>
      ))}
    </div>
  )
}
export function Dialog({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null),
    id = useId()
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    d.querySelector("input")?.focus()
    return () => d.close()
  }, [])
  return (
    <dialog
      className={wide ? "wide" : ""}
      ref={ref}
      aria-labelledby={id}
      onCancel={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
    >
      <div className="dialog-inner">
        <div className="panelhead sticky">
          <h2 id={id}>{title}</h2>
          <button className="icon" aria-label="Close dialog" onClick={onClose}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
export function Methods() {
  const w = useWork()
  return (
    <button className="textlink" onClick={w.help}>
      <BookOpen /> Methodology
    </button>
  )
}
export function disabledMessage(country: string, reason: string) {
  return economies[country] + " · " + reason
}
export function useModels() {
  return useQuery("all-models", (signal) => request("models", { limit: 200 }, signal))
}
export function ModeNotice({ country, module }: { country: string; module: string }) {
  return (
    <Empty
      title={module + " unavailable for " + economies[country]}
      text={
        country === "IND"
          ? module === "GDP nowcast"
            ? "India has 9–10 aligned GDP and industrial-production quarters. The minimum is 60 training quarters plus 12 holdouts. No verified historical release panel is available."
            : module === "Simulation"
              ? "India lacks a continuous aligned GDP, production and credit panel. The simulator requires 80 training quarters plus 16 evaluation origins."
              : "This model is unavailable for India."
          : "There is no approved model for this target."
      }
    >
      <LinkTo page="observatory">Check data coverage</LinkTo>
    </Empty>
  )
}
export const shortDate = (date: string) => period(date, "D")
