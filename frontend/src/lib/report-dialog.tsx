"use client"
import { useState, useEffect, useRef } from "react"
import { FileDown, Globe2 } from "lucide-react"
import { Dialog, Flag, useWork } from "./ui"
import { S, downloadBrief, errorText } from "./api"

type Scope = S["BriefRequest"]["scope"]
export function ReportDialog({
  snapshot,
  registry,
  scenario,
  close,
}: {
  snapshot: string
  registry: string
  scenario?: S["Spec"]
  close: () => void
}) {
  const w = useWork()
  const [choice, choose] = useState<Scope>(
    w.page === "compare" ? "both" : w.country === "IND" ? "IND" : "USA",
  )
  const [include, setInclude] = useState(true)
  const [busy, pending] = useState(false)
  const [error, fail] = useState("")
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  async function generate() {
    if (busy) return
    const ctrl = (controller.current = new AbortController())
    pending(true)
    fail("")
    try {
      await downloadBrief(
        {
          scope: choice,
          snapshot_id: snapshot,
          registry_id: registry,
          perspectives: Object.fromEntries(
            Object.entries(w.examples || {}).filter(([code]) => choice === "both" || choice === code),
          ),
          scenario: choice !== "IND" && include ? scenario : undefined,
        },
        ctrl.signal,
      )
      close()
    } catch (e) {
      if (!ctrl.signal.aborted) fail(errorText(e))
    } finally {
      if (!ctrl.signal.aborted) pending(false)
    }
  }
  return (
    <Dialog title="Export research brief" onClose={close}>
      <div className="brief-picker">
        <p>Each brief covers recent growth, household prices, forecasts and the data behind them.</p>
        <fieldset disabled={busy}>
          <legend>Include in report</legend>
          {(["USA", "IND", "both"] as const).map((c) => (
            <label key={c}>
              {c === "both" ? <Globe2 /> : <Flag country={c} />}
              <span>{c === "USA" ? "United States" : c === "IND" ? "India" : "Both economies"}</span>
              <input
                type="radio"
                name="edition"
                value={c}
                checked={choice === c}
                onChange={() => choose(c)}
              />
            </label>
          ))}
        </fieldset>
        {choice !== "IND" &&
          (scenario ? (
            <label className="include">
              <input
                type="checkbox"
                checked={include}
                onChange={(e) => setInclude(e.target.checked)}
                disabled={busy}
              />{" "}
              Include the last US scenario run in this session
            </label>
          ) : (
            <p className="sub">Run a US scenario in Scenario Studio to include it in the brief.</p>
          ))}
        <p className="sub">
          Includes charts, available predictions, model checks and your Perspectives settings. Untouched
          scenarios use labeled examples. Review provider terms before sharing.
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="primary" onClick={generate} disabled={busy}>
          <FileDown />
          {busy ? "Preparing report…" : "Download PDF"}
        </button>
      </div>
    </Dialog>
  )
}
