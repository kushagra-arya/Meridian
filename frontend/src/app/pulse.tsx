"use client"
import { Activity } from "lucide-react"
import { request, series } from "@/lib/api"
import { fmt, metrics, period, seriesGrid, shift, val } from "@/lib/format"
import { Flag, useQuery } from "@/lib/ui"
import { Spark } from "@/lib/chart"

export function Pulse() {
  const q = useQuery("landing-pulse", async (signal) => {
    const health = await request("status", {}, signal)
    const start = shift(health.review_day, -36)
    return Promise.all(
      (["USA", "IND"] as const).flatMap((c) =>
        metrics[c].slice(0, 2).map((id) => series(id, signal, { start })),
      ),
    )
  })
  return (
    <section className="pulse" aria-label="Latest economic readings">
      <div className="wrap">
        <div className="pulse-name">
          <Activity />
          Latest readings<small>Year over year</small>
        </div>
        {q.error ? (
          <button className="pulse-retry" onClick={q.retry}>
            Readings unavailable · Retry
          </button>
        ) : q.loading ? (
          <div className="skeleton" role="status" aria-label="Loading indicators" />
        ) : (
          q.data?.map((s) => {
            const d = s.context.definition,
              current = s.context.latest_valid,
              quarterly = d.frequency === "Q"
            const values = seriesGrid(s).values
            const us = d.country_iso3 === "USA"
            const name = quarterly ? "GDP growth" : "inflation"
            return (
              <a
                key={d.series_id}
                href={
                  "/dashboard?view=explorer&country=" +
                  d.country_iso3 +
                  "&id=" +
                  encodeURIComponent(d.series_id)
                }
                title={d.attribution + " · Year over year"}
              >
                <span>
                  <Flag country={d.country_iso3} />
                  {us ? "US" : "India"} {name}
                </span>
                <div>
                  <b>{fmt(val(current ?? undefined), 2, "%")}</b>
                  <Spark
                    values={values.slice(quarterly ? -12 : -24)}
                    color={quarterly ? "var(--accent)" : "var(--copper)"}
                  />
                </div>
                <small>
                  {current ? period(current.period_start, d.frequency, !us && quarterly) : "No reading"} ·{" "}
                  {us ? "FRED" : "MoSPI"}
                  {s.context.freshness === "stale" ? " · Stale" : ""}
                </small>
                <small className="pulse-key">
                  {quarterly ? "Change in economic output" : "Change in consumer prices"}
                </small>
              </a>
            )
          })
        )}
      </div>
    </section>
  )
}
