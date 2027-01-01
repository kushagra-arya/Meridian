"use client"
import { useEffect, useRef, useState, useId } from "react"
import type { ECharts } from "echarts/core"
import { Table2, Maximize2, Undo2, BarChart3 } from "lucide-react"
import { Trace, Band, chartLabel, visibleKey } from "./chart-data"
import { Dialog, Empty, Table } from "./ui"
import { fmt, palette } from "./format"
import { useTheme } from "./theme"
type Props = {
  title: string
  story: string
  dates: string[]
  freq: string
  traces: Trace[]
  unit: string
  bands?: Band[]
  marks?: string[]
  height?: number
  fiscal?: boolean
  zoom?: boolean
  big?: boolean
}
export function Story({ children }: { children: string }) {
  return <p className="story">{children}</p>
}
export function Chart(props: Props) {
  const theme = useTheme()
  const { title, dates, freq, traces, unit, bands = [], marks = [], height = 295, fiscal, zoom, big } = props
  const ref = useRef<HTMLDivElement>(null),
    graph = useRef<ECharts | null>(null),
    cursor = useRef(0)
  const [hidden, toggle] = useState<string[]>([]),
    [mode, setMode] = useState(""),
    [hint, setHint] = useState(""),
    [error, setError] = useState(false)
  const [small, setSmall] = useState(false)
  const zoomWindow = useRef<{
    dates: string
    start: number
    end: number
  } | null>(null)
  const dateKey = JSON.stringify(dates)
  const names = traces.map((t) => t.name).join("|")
  useEffect(() => toggle([]), [names])
  const labels = dates.map((d) => chartLabel(d, freq, fiscal))
  const key = JSON.stringify([props, hidden])
  const enabled = traces
    .map((t, i) => ({ ...t, color: t.color || palette[i] }))
    .filter((t) => !hidden.includes(t.name))
  const empty = !dates.length || !traces.some((t) => t.values.some((v) => v !== null))
  useEffect(() => {
    const node = ref.current
    if (!node || empty || error) return
    let disposed = false,
      obs: ResizeObserver | undefined
    import("./plot")
      .then(({ ec }) => {
        if (disposed) return
        const g = ec.init(node, undefined, { renderer: "svg" })
        graph.current = g
        const compact = node.clientWidth < 540
        const css = getComputedStyle(node)
        const token = (key: string) => css.getPropertyValue("--" + key).trim()
        const color = (value: string) =>
          value.startsWith("var(") ? css.getPropertyValue(value.slice(4, -1)).trim() : value
        const fills = bands.filter((b) => !hidden.includes(b.name))
        const plotted = enabled.flatMap((t) => t.values).filter((v) => v != null)
        const span = Math.max(...plotted) - Math.min(...plotted)
        const [one, two] = enabled.map((t) => t.values.at(-1))
        const tight = enabled.length === 2 && one != null && two != null && Math.abs(one - two) <= span * 0.18
        const line = enabled.map((trace, i) => {
          const t = { ...trace, color: color(trace.color) }
          const bar = t.style === "bar",
            point = t.style === "point"
          const dashed = t.style && ["forecast", "estimate", "projection"].includes(t.style)
          const last = t.values.findLastIndex((v) => v !== null)
          const data = t.values.map((v, j) =>
            v === null
              ? null
              : bar
                ? {
                    value: v,
                    itemStyle: { color: v < 0 ? token("down") : t.color },
                  }
                : {
                    value: v,
                    symbolSize:
                      j === last && !point && t.end
                        ? 8
                        : point ||
                            dashed ||
                            t.values.length < 10 ||
                            (t.values[j - 1] == null && t.values[j + 1] == null)
                          ? 6
                          : 0,
                    itemStyle: {
                      color: t.color,
                      borderWidth: j === last ? 1.5 : 0,
                      borderColor: token("panel"),
                    },
                  },
          )
          return {
            type: bar ? "bar" : "line",
            name: t.name,
            data,
            barMaxWidth: 34,
            color: t.color,
            connectNulls: false,
            smooth: false,
            showAllSymbol: true,
            symbol: "circle",
            lineStyle: {
              color: t.color,
              width: point ? 0 : 2.35,
              type: dashed ? (t.style === "estimate" ? "dotted" : "dashed") : "solid",
            },
            emphasis: { disabled: true },
            areaStyle: t.fill
              ? {
                  color: new ec.graphic.LinearGradient(0, 0, 0, 1, [
                    { offset: 0, color: t.color + "36" },
                    { offset: 1, color: t.color + "02" },
                  ]),
                }
              : undefined,
            markPoint:
              t.end && last >= 0 && !small
                ? {
                    symbol: "rect",
                    symbolSize: [0, 0],
                    data: [{ coord: [last, t.values[last]], value: t.values[last] }],
                    label: {
                      show: true,
                      formatter: fmt(t.values[last], 2, unit === "%" ? "%" : ""),
                      color: token("chart-label"),
                      fontSize: 11,
                      fontWeight: 650,
                      backgroundColor: t.color,
                      padding: [4, 6],
                      borderRadius: 3,
                      position: "right",
                      distance: 9,
                      offset: tight ? [0, one! >= two! === (i === 0) ? -11 : 11] : [0, 0],
                    },
                  }
                : undefined,
            markLine:
              i === 0 && marks.length
                ? {
                    silent: true,
                    symbol: "none",
                    label: { show: false },
                    lineStyle: { color: token("series-2"), type: "dashed" },
                    data: marks.map((d) => ({ xAxis: dates.indexOf(d) })).filter((m) => m.xAxis >= 0),
                  }
                : undefined,
          }
        })
        const shade = fills.map((b) => ({
          type: "custom",
          name: b.name,
          silent: true,
          clip: true,
          z: 0,
          encode: { x: 0, y: [1, 2] },
          data: b.bounds.map((pair, j) => [j, pair?.[0] ?? null, pair?.[1] ?? null]),
          renderItem: (
            { dataIndex: j }: { dataIndex: number },
            api: { coord: (p: number[]) => number[] },
          ) => {
            const pair = b.bounds[j],
              prev = b.bounds[j - 1]
            if (!pair) return
            const low = api.coord([j, pair[0]]),
              high = api.coord([j, pair[1]])
            const pts = prev
              ? [api.coord([j - 1, prev[0]]), low, high, api.coord([j - 1, prev[1]])]
              : [
                  [low[0] - 5, low[1]],
                  [low[0] + 5, low[1]],
                  [high[0] + 5, high[1]],
                  [high[0] - 5, high[1]],
                ]
            return {
              type: "polygon",
              shape: { points: pts },
              style: {
                fill: color(b.color || palette[0]),
                opacity: b.name.startsWith("95%") ? 0.19 : 0.34,
              },
            }
          },
        }))
        const count = small ? 4 : 7
        const ticks = Math.max(1, Math.ceil((dates.length - 1) / (fiscal ? count - 1 : count)))
        const format = (i: number) =>
          [
            labels[i],
            ...enabled.map(
              (t) =>
                t.name +
                "   " +
                fmt(
                  t.values[i],
                  unit === "pp" || title === "Conditional GDP paths" ? 4 : 2,
                  unit === "%" ? "%" : " " + unit,
                ),
            ),
            ...fills.map((b) => b.name + "   " + (b.bounds[i]?.map((x) => fmt(x)).join(" to ") ?? "—")),
          ].join("\n")
        const opt = {
          animation: false,
          textStyle: { fontFamily: "Geist Variable, sans-serif" },
          grid: {
            left: 8,
            right: !small && enabled.some((t) => t.end) ? 68 : 16,
            top: 15,
            bottom: zoom ? 54 : 7,
            containLabel: true,
          },
          tooltip: {
            trigger: "axis",
            renderMode: "richText",
            confine: true,
            backgroundColor: token("panel"),
            borderColor: token("control-edge"),
            padding: 12,
            textStyle: { color: token("ink"), fontSize: 12, lineHeight: 21 },
            axisPointer: {
              lineStyle: { color: token("muted"), type: "dashed" },
            },
            formatter: (p: { dataIndex: number }[]) => format(p[0]?.dataIndex ?? 0),
          },
          xAxis: {
            type: "category",
            data: labels,
            boundaryGap: enabled.some((t) => t.style === "bar") || fills.length > 0 || dates.length < 6,
            axisTick: { show: false },
            axisLine: { show: false },
            axisLabel: {
              interval: ticks - 1,
              showMinLabel: true,
              showMaxLabel: true,
              hideOverlap: true,
              margin: 14,
              color: token("sub"),
              fontSize: 11,
            },
          },
          yAxis: {
            type: "value",
            scale: !enabled.some((t) => t.style === "bar"),
            splitNumber: 5,
            axisLine: { show: false },
            splitLine: { lineStyle: { color: token("grid"), type: "dashed" } },
            axisLabel: {
              margin: 12,
              color: token("sub"),
              fontSize: 11,
              formatter: (a: number) =>
                Intl.NumberFormat("en", {
                  notation: "compact",
                  maximumFractionDigits: 3,
                }).format(a) + (unit === "%" ? "%" : ""),
            },
          },
          dataZoom: zoom
            ? [
                {
                  type: "inside",
                  zoomOnMouseWheel: "ctrl",
                  moveOnMouseMove: "shift",
                  filterMode: "none",
                },
                {
                  type: "slider",
                  filterMode: "none",
                  showDetail: false,
                  height: 18,
                  bottom: 4,
                  showDataShadow: false,
                  borderColor: token("control-edge"),
                  backgroundColor: token("inset"),
                  fillerColor: token("slider"),
                  handleStyle: {
                    color: token("accent"),
                    borderColor: token("accent"),
                  },
                  moveHandleStyle: { color: token("strong-edge") },
                },
              ]
            : undefined,
          series: [...line, ...shade],
        }
        g.setOption(opt)
        const saved = zoomWindow.current
        if (zoom && saved?.dates === dateKey)
          g.dispatchAction({
            type: "dataZoom",
            start: saved.start,
            end: saved.end,
          })
        cursor.current = dates.length - 1
        setSmall(compact)
        obs = new ResizeObserver(() => {
          if (!disposed) {
            setSmall(node.clientWidth < 540)
            g.resize()
          }
        })
        obs.observe(node)
      })
      .catch(() => {
        if (!disposed) setError(true)
      })
    return () => {
      disposed = true
      obs?.disconnect()
      if (zoom && graph.current) {
        const options = graph.current.getOption().dataZoom as {
          start: number
          end: number
        }[]
        if (options?.[0])
          zoomWindow.current = {
            dates: dateKey,
            start: options[0].start,
            end: options[0].end,
          }
      }
      graph.current?.dispose()
      graph.current = null
    }
  }, [key, empty, error, small, theme])
  if (empty) return <Empty />
  function reveal(j: number) {
    cursor.current = j
    setHint(labels[j] + " · " + enabled.map((t) => t.name + " " + fmt(t.values[j]) + " " + unit).join(" · "))
    graph.current?.dispatchAction({
      type: "showTip",
      seriesIndex: 0,
      dataIndex: j,
    })
  }
  return (
    <div className="chart">
      <div className="chart-tools">
        <div className="legend">
          {[...traces, ...bands].map((t, i) => (
            <button
              key={t.name}
              onClick={() =>
                toggle((prev) =>
                  prev.includes(t.name)
                    ? prev.filter((k) => k !== t.name)
                    : enabled.length === 1 && "values" in t
                      ? prev
                      : [...prev, t.name],
                )
              }
              aria-pressed={!hidden.includes(t.name)}
              disabled={enabled.length === 1 && "values" in t && !hidden.includes(t.name)}
            >
              <i
                className={"values" in t ? t.style : t.name.startsWith("95%") ? "band outer" : "band"}
                style={{
                  color: t.color || palette["values" in t ? i % palette.length : 0],
                }}
              />
              {t.name}
            </button>
          ))}
        </div>
        <div className="actions">
          <span className="axis-unit">{unit}</span>
          {zoom && (
            <button
              className="icon"
              title="Reset zoom"
              aria-label="Reset zoom"
              onClick={() =>
                graph.current?.dispatchAction({
                  type: "dataZoom",
                  start: 0,
                  end: 100,
                })
              }
            >
              <Undo2 />
            </button>
          )}
          <button
            className="icon"
            title="View data"
            aria-label={"View data for " + title}
            onClick={() => setMode("table")}
          >
            <Table2 />
          </button>
          {!big && (
            <button
              className="icon"
              title="Expand chart"
              aria-label={"Expand " + title}
              onClick={() => setMode("full")}
            >
              <Maximize2 />
            </button>
          )}
        </div>
      </div>
      {error ? (
        <Empty title="Chart failed to load" text="Use View data to read the series." />
      ) : (
        <div
          tabIndex={0}
          role="group"
          aria-label={title + ", " + unit + ". Use left and right arrows to read points."}
          className="canvas"
          ref={ref}
          style={{ height: big ? "56vh" : height }}
          onKeyDown={(e) => {
            if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
              e.preventDefault()
              reveal(visibleKey(cursor.current, e.key, dates.length))
            }
          }}
          onBlur={() => {
            setHint("")
            graph.current?.dispatchAction({ type: "hideTip" })
          }}
        />
      )}
      <span className="sr-only" aria-live="polite">
        {hint}
      </span>
      {!error && <Story>{props.story}</Story>}
      {mode && (
        <Dialog title={title + " · " + unit} wide onClose={() => setMode("")}>
          {mode === "full" ? (
            <Chart {...props} big />
          ) : (
            <Table
              caption={title}
              headers={["Period", ...traces.map((t) => t.name), ...bands.map((b) => b.name)]}
              rows={labels
                .map((l, i) => [
                  l,
                  ...traces.map((t) => fmt(t.values[i], title === "Conditional GDP paths" ? 4 : 3)),
                  ...bands.map((b) => b.bounds[i]?.map((n) => fmt(n, 3)).join(" – ") ?? "—"),
                ])
                .reverse()}
            />
          )}
        </Dialog>
      )}
    </div>
  )
}
export function Spark({ values, color }: { values: (number | null)[]; color: string }) {
  const id = useId().replaceAll(":", "")
  const a = values.filter((v) => v != null)
  if (!a.length) return <BarChart3 />
  const lo = Math.min(...a),
    hi = Math.max(...a)
  const xy = values.map((v, i) =>
    v === null
      ? ""
      : ((i * 120) / Math.max(values.length - 1, 1)).toFixed(2) +
        "," +
        (hi === lo ? 20 : 36 - (32 * (v - lo)) / (hi - lo)).toFixed(2),
  )
  return (
    <svg aria-hidden="true" viewBox="-1 0 124 42" preserveAspectRatio="none" className="spark">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity=".21" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {xy
        .join(" ")
        .split(/\s{2,}/)
        .map((s, i) => {
          const pts = s.trim().split(" ")
          if (!s.trim()) return null
          const start = pts[0].split(",")[0],
            end = pts.at(-1)!.split(",")[0]
          return (
            <g key={i}>
              <polygon points={start + ",42 " + s + " " + end + ",42"} fill={"url(#" + id + ")"} />
              <polyline
                points={s}
                fill="none"
                vectorEffect="non-scaling-stroke"
                strokeWidth={1.8}
                stroke={color}
                strokeLinejoin="round"
              />
              <circle cx={end} cy={pts.at(-1)!.split(",")[1]} r="2.1" fill={color} />
            </g>
          )
        })}
    </svg>
  )
}
