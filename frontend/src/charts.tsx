import { echarts } from './Chart'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Result, Series } from './api'
import { useColors } from './theme'
import { num, toWall } from './util'

const FONT = 'Noto Sans, sans-serif'
type Line = { key: string; name: string; color: string; dash: 'solid' | number[]; width: number; data: (number | null)[] }

function Plot({ time, tz, lines, unit, height, group, areas, band, onPick, label, zoom }: {
  time: number[]; tz: string; lines: Line[]; unit: string; height: number; group: string; areas?: { start: string; end: string }[]
  band?: { lo: (number | null)[]; hi: (number | null)[]; name: string }; onPick?: (ms: number) => void; label: string; zoom?: boolean
}) {
  const C = useColors()
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)
  const pick = useRef(onPick)
  useEffect(() => { pick.current = onPick }, [onPick])
  const wall = useMemo(() => time.map((t) => toWall(t, tz)), [time, tz])
  useEffect(() => {
    const c = echarts.init(box.current!)
    chart.current = c
    c.group = group
    echarts.connect(group)
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(box.current!)
    return () => { ro.disconnect(); c.dispose() }
  }, [group])
  useEffect(() => {
    const c = chart.current!
    const xy = (d: (number | null)[]) => wall.map((t, i) => [t, d[i]])
    const base = { type: 'line' as const, showSymbol: false, symbol: 'none', connectNulls: false, animation: false }
    const bandSeries = band ? [
      { ...base, name: 'band-lo', stack: 'b', stackStrategy: 'all' as const, silent: true, lineStyle: { opacity: 0 }, data: xy(band.lo), tooltip: { show: false } },
      { ...base, name: band.name, stack: 'b', stackStrategy: 'all' as const, silent: true, lineStyle: { opacity: 0 }, itemStyle: { color: C.band }, areaStyle: { color: C.band },
        data: xy(band.hi.map((h, i) => h == null || band.lo[i] == null ? null : h - band.lo[i]!)) },
    ] : []
    c.setOption({
      aria: { enabled: true, label: { description: label } }, textStyle: { fontFamily: FONT, fontSize: 13 }, useUTC: true, animation: false,
      grid: { left: 58, right: 18, top: 40, bottom: zoom ? 72 : 32 },
      legend: { top: 4, left: 50, itemWidth: 34, itemGap: 20, textStyle: { fontSize: 13, color: C.ink }, data: [...lines.map((l) => l.name), ...(band ? [{ name: band.name, icon: 'rect' }] : [])] },
      xAxis: { type: 'time', axisLabel: { color: C.mute, fontSize: 12, hideOverlap: true, formatter: { year: '{yyyy}', month: '{d} {MMM}', day: '{d} {MMM}', hour: '{HH}:{mm}', minute: '{HH}:{mm}' } }, axisLine: { lineStyle: { color: C.mute } } },
      yAxis: { type: 'value', name: unit, nameTextStyle: { color: C.mute, align: 'right', padding: [0, 6, 0, 0] }, axisLabel: { color: C.mute }, splitLine: { lineStyle: { color: C.rule } } },
      dataZoom: zoom ? [{ type: 'slider', height: 22, bottom: 10, filterMode: 'none', labelFormatter: '', borderColor: C.rule, textStyle: { color: C.mute } }, { type: 'inside', zoomOnMouseWheel: 'ctrl', filterMode: 'none' }]
        : [{ type: 'inside', zoomOnMouseWheel: 'ctrl', filterMode: 'none' }],
      tooltip: { trigger: 'axis', confine: true, transitionDuration: 0, backgroundColor: C.tip, borderColor: C.rule, textStyle: { fontSize: 13, color: C.ink },
        formatter: (ps: unknown) => {
          const i = (ps as { dataIndex: number }[])[0]?.dataIndex
          if (i == null) return ''
          const d = new Date(wall[i]).toISOString()
          const rows = lines.map((l) => `<tr><td><span style="display:inline-block;width:18px;border-top:3px ${l.dash === 'solid' ? 'solid' : l.key === 'ml_kw' ? 'dotted' : 'dashed'} ${l.color};vertical-align:middle"></span> ${l.name}</td><td style="text-align:right;padding-left:14px"><b>${l.data[i] == null ? 'no reading' : num(l.data[i], 1)}</b></td></tr>`)
          if (band && band.lo[i] != null) rows.push(`<tr><td>${band.name}</td><td style="text-align:right;padding-left:14px">${num(band.lo[i], 0)} to ${num(band.hi[i], 0)}</td></tr>`)
          return `${d.slice(0, 10)} ${d.slice(11, 16)}<table>${rows.join('')}</table>${unit}`
        } },
      series: [...bandSeries, ...lines.map((l, k) => ({ ...base, name: l.name, data: xy(l.data), color: l.color, z: 5 + k, lineStyle: { width: l.width, type: l.dash, color: l.color },
        ...(k === 0 && areas?.length ? { markArea: { silent: true, itemStyle: { color: C.flag }, data: areas.map((a) => [{ xAxis: toWall(Date.parse(a.start), tz) }, { xAxis: toWall(Date.parse(a.end), tz) }]) } } : {}) }))],
    }, { notMerge: true })
    const click = (e: { offsetX: number; offsetY: number }) => {
      if (!pick.current || !c.containPixel('grid', [e.offsetX, e.offsetY])) return
      const x = c.convertFromPixel({ seriesIndex: 0 }, [e.offsetX, e.offsetY])[0]
      let b = 0
      for (let i = 0; i < wall.length; i++) if (wall[i] <= x) b = i
      pick.current(time[b])
    }
    c.getZr().on('click', click)
    return () => { c.getZr()?.off('click', click) }
  }, [wall, time, tz, lines, unit, areas, band, label, zoom, C])
  return <div ref={box} style={{ height }} role="img" aria-label={label} />
}

export function GenerationCharts({ ts, result, onPick, original }: { ts: Series; result: Result; onPick?: (ms: number) => void; original?: Series }) {
  const s = ts.series
  const C = useColors()
  const [band, setBand] = useState(true)
  const lines = useMemo<Line[]>(() => [
    ...(original ? [{ key: 'orig', name: 'Original measured', color: C.original, dash: 'solid' as const, width: 4, data: original.series.measured_kw }] : []),
    { key: 'physics_kw', name: 'Physics estimate', color: C.physics, dash: [8, 5], width: 2, data: s.physics_kw },
    ...(result.models.ml ? [{ key: 'ml_kw', name: 'Learned estimate', color: C.ml, dash: [2, 3], width: 2.4, data: s.ml_kw }] : []),
    { key: 'measured_kw', name: original ? 'Altered measured' : 'Measured', color: C.measured, dash: 'solid' as const, width: 2.2, data: s.measured_kw },
  ], [s, result, original, C])
  const sun = useMemo<Line[]>(() => [{ key: 'ghi', name: 'Horizontal sunlight (GHI)', color: C.sun, dash: 'solid', width: 2, data: s.ghi }], [s, C])
  const b = useMemo(() => band && result.models.ml ? { lo: s.ml_lo, hi: s.ml_hi, name: 'Learned 90% range' } : undefined, [band, s, result])
  return <div className="charts">
    <div className="chart-head"><h2>Generation</h2>
      {result.models.ml && <label className="check"><input type="checkbox" checked={band} onChange={(e) => setBand(e.target.checked)} /> Show 90% range</label>}</div>
    <Plot time={ts.time} tz={ts.timezone} lines={lines} unit="kW" height={320} group="main" areas={result.events} band={b} onPick={onPick}
      label={`Measured, physics and learned AC power. ${result.events.length} review events are shaded.`} />
    <h2>Sunlight from the weather feed</h2>
    <Plot time={ts.time} tz={ts.timezone} lines={sun} unit="W/m²" height={230} group="main" areas={result.events} onPick={onPick} zoom label="Global horizontal irradiance used as model input" />
    <p className="note">Drag the slider to zoom both charts. {onPick && 'Select a point to inspect that interval. '}Breaks in a line are missing readings{result.events.length > 0 && '; red shading marks review events'}.</p>
  </div>
}
