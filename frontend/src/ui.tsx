import { useMutation, type UseMutationResult, useQuery, type UseQueryResult } from '@tanstack/react-query'
import { Download, Expand, Image as ImageIcon } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError, auth, type J } from './api'
import { axis, base, echarts } from './Chart'
import { type Source, SRC, useApp } from './state'
import { type Colors, useColors } from './theme'
import { num } from './util'

export function useApi(path: string | null, opt: { every?: number | false; keep?: boolean } = {}): UseQueryResult<J, Error> {
  return useQuery<J, Error>({ queryKey: ['p', path], enabled: !!path, queryFn: () => api<J>(path!), retry: (n, e) => !(e instanceof ApiError && e.code !== 'server_down') && n < 2, refetchInterval: opt.every ?? false, placeholderData: opt.keep ? (p: J) => p : undefined })
}
export function useSend<V = void>(f: (v: V) => { path: string; method?: string; body?: unknown; form?: FormData }, done?: (d: J, v: V) => void): UseMutationResult<J, Error, V> {
  return useMutation<J, Error, V>({ mutationFn: (v) => { const { path, ...i } = f(v); return api<J>(path, { method: 'POST', ...i }) }, onSuccess: done })
}

export const Title = ({ title, children, right }: { title: string; children?: ReactNode; right?: ReactNode }) => <div className="page-head"><div className="page-title"><h1>{title}</h1>{children && <p>{children}</p>}</div>{right && <div className="row">{right}</div>}</div>
export const Panel = ({ title, right, children, note, className = '' }: { title?: ReactNode; right?: ReactNode; children: ReactNode; note?: ReactNode; className?: string }) => <section className={`panel ${className}`}>{(title || right) && <div className="head">{title && <h2>{title}</h2>}{right && <div className="row">{right}</div>}</div>}{children}{note && <p className="note">{note}</p>}</section>
export const Err = ({ e }: { e: Error | null | undefined }) => e ? <p className="err" role="alert">{e.message}</p> : null
export const Loading = ({ what = 'Loading' }: { what?: string }) => <div className="loading" role="status">{what}</div>
export const Stat = ({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) => <div className="stat"><dt>{label}</dt><dd>{value}</dd>{sub && <dd className="note">{sub}</dd>}</div>
export const Stats = ({ children }: { children: ReactNode }) => <dl className="stats">{children}</dl>

/** Loading, error and empty states in one place. */
export function Load({ q, what, children }: { q: UseQueryResult<J, Error>; what?: string; children: (d: J) => ReactNode }) {
  if (q.data) return <>{children(q.data)}</>
  if (q.isError) {
    const code = q.error instanceof ApiError ? q.error.code : ''
    return <div className="panel empty" role="alert"><h2>{code === 'no_hourly_dataset' ? 'No hourly dataset for this plant' : 'This could not be loaded'}</h2><p>{q.error.message}</p><div className="row">{code === 'no_hourly_dataset' ? <OpenCase /> : <button onClick={() => void q.refetch()}>Try again</button>}{code === 'no_hourly_dataset' && <Link className="btn" to="/digital-twin">Open the digital twin</Link>}</div></div>
  }
  return <Loading what={what} />
}
export function OpenCase({ label = 'Open verified research case, PVDAQ 2107' }: { label?: string }) {
  const { plants, open } = useApp(), p = plants.find((x) => x.hourly)
  return <button className="primary" disabled={!p} onClick={() => { if (p) { open({ plant: p.id, start: '2019-06-15', end: '2019-06-15' }) } }}>{label}</button>
}

export function Table({ head, rows, num: n = [], empty = 'Nothing to show.', cap }: { head: ReactNode[]; rows: ReactNode[][]; num?: number[]; empty?: string; cap?: string }) {
  if (!rows.length) return <p className="note">{empty}</p>
  return <div className="scroll"><table>{cap && <caption>{cap}</caption>}<thead><tr>{head.map((h, i) => <th key={i} className={n.includes(i) ? 'n' : ''}>{h}</th>)}</tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={n.includes(j) ? 'n' : ''}>{c}</td>)}</tr>)}</tbody></table></div>
}

export interface Serie { name: string; data: (number | null)[]; color?: string; dash?: 'solid' | 'dashed' | 'dotted'; bar?: boolean; width?: number; stack?: string; area?: boolean; hidden?: boolean; points?: boolean }
const cell = (v: unknown) => { const t = v == null ? '' : String(v); return /^[=+\-@]/.test(t) && Number.isNaN(Number(t)) ? `'${t}` : /[",\n]/.test(t) ? `"${t.replaceAll('"', '""')}"` : t }
export function saveCsv(name: string, rows: unknown[][]) { save(name, new Blob(['\uFEFF' + rows.map((r) => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv' })) }
export function save(name: string, b: Blob | string) { const a = document.createElement('a'), u = typeof b === 'string' ? b : URL.createObjectURL(b); a.href = u; a.download = name; a.click(); if (typeof b !== 'string') setTimeout(() => URL.revokeObjectURL(u), 5000) }
/** Authenticated download. */
export async function fetchFile(path: string) { const r = await fetch(`/api/v1${path}`, { headers: auth() }); if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message ?? 'The file could not be downloaded.'); save(/filename="(.+?)"/.exec(r.headers.get('content-disposition') ?? '')?.[1] ?? 'download', await r.blob()) }
export function FileButton({ path, children, primary }: { path: string; children: ReactNode; primary?: boolean }) {
  const m = useMutation({ mutationFn: () => fetchFile(path) })
  return <><button className={primary ? 'primary' : ''} disabled={m.isPending} onClick={() => m.mutate()}><Download size={17} aria-hidden /> {children}</button><Err e={m.error} /></>
}

/** ECharts with hover, zoom, CSV, image and full-screen controls. `make` builds the option from the current theme colours. */
export function Plot({ make, deps, height = 300, label, name, csv, onPick, group }: { make: (c: Colors) => object; deps: unknown[]; height?: number; label: string; name: string; csv?: () => unknown[][]; onPick?: (i: number, s: string) => void; group?: string }) {
  const c = useColors(), box = useRef<HTMLDivElement>(null), wrap = useRef<HTMLDivElement>(null), ch = useRef<echarts.ECharts | null>(null), pick = useRef(onPick), [full, setFull] = useState(false)
  useEffect(() => { pick.current = onPick })
  useEffect(() => {
    const x = echarts.init(box.current!)
    ch.current = x
    if (group) { x.group = group; echarts.connect(group) }
    x.on('click', (p) => pick.current?.(p.dataIndex, p.seriesName ?? ''))
    const ro = new ResizeObserver(() => x.resize()), fs = () => setFull(document.fullscreenElement === wrap.current)
    ro.observe(box.current!)
    document.addEventListener('fullscreenchange', fs)
    return () => { ro.disconnect(); document.removeEventListener('fullscreenchange', fs); x.dispose() }
  }, [group])
  // The caller lists what its option depends on.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { ch.current?.setOption({ ...base(c), ...make(c), aria: { enabled: true, label: { description: label } } }, { notMerge: true }) }, [c, label, ...deps])
  return <div className="plot" ref={wrap}><div className="plot-tools">{csv && <button title="Download chart data as CSV" aria-label={`Download ${name} data as CSV`} onClick={() => saveCsv(`${name}.csv`, csv())}><Download size={15} /></button>}
    <button title="Download chart as PNG" aria-label={`Download ${name} as an image`} onClick={() => save(`${name}.png`, ch.current!.getDataURL({ pixelRatio: 3, backgroundColor: c.panel }))}><ImageIcon size={15} /></button>
    <button title="Full screen" aria-label={`Show ${name} full screen`} onClick={() => void (document.fullscreenElement ? document.exitFullscreen() : wrap.current?.requestFullscreen())}><Expand size={15} /></button></div>
    <div ref={box} style={{ height: full ? '88vh' : height }} role="img" aria-label={label} /></div>
}

/** Lines or bars over categories: the common case. */
export function XY({ x, series, unit, height, label, name, zoom, onPick, min, max, digits = 0, group, marks, xName }: { x: string[]; series: Serie[]; unit: string; height?: number; label: string; name: string; zoom?: boolean; onPick?: (i: number) => void; min?: number; max?: number; digits?: number; group?: string; marks?: { from: string; to: string }[]; xName?: string }) {
  const s = series.filter((q) => !q.hidden), wrap = s.some((q) => q.bar) && x.length <= 16 && x.some((k) => k.length > 7)
  return <Plot height={height} label={label} name={name} group={group} onPick={onPick} deps={[x, series, unit, zoom, min, max, digits, marks]} csv={() => [['', ...s.map((q) => `${q.name} (${unit})`)], ...x.map((k, i) => [k, ...s.map((q) => q.data[i])])]}
    make={(c) => ({ grid: { left: 64, right: 16, top: 40, bottom: zoom ? 66 : wrap ? 62 : xName ? 46 : 30 }, tooltip: { ...base(c).tooltip, trigger: 'axis', valueFormatter: (v: unknown) => v == null ? 'no value' : `${num(v as number, digits)} ${unit}` },
      legend: { ...base(c).legend, type: 'scroll', left: 60, right: 100, data: s.map((q) => q.name) }, xAxis: { type: 'category', data: x, ...axis(c), splitLine: { show: false }, ...(xName ? { name: xName, nameLocation: 'middle', nameGap: 28 } : {}), axisLabel: wrap ? { color: c.mute, interval: 0, width: Math.max(44, Math.floor(980 / x.length) - 6), overflow: 'break', fontSize: 11, lineHeight: 13 } : { color: c.mute, hideOverlap: true } }, yAxis: { type: 'value', scale: min == null && !s.some((q) => q.bar), min, max, ...axis(c, unit), nameTextStyle: { color: c.mute, align: 'right', padding: [0, 6, 0, 0] } },
      dataZoom: zoom ? [{ type: 'slider', height: 20, bottom: 8, borderColor: c.rule, labelFormatter: '' }, { type: 'inside', zoomOnMouseWheel: 'ctrl' }] : [],
      series: s.map((q, i) => { const col = q.color ?? [c.measured, c.ground, c.nasa, c.nsrdb, c.sun][i % 5]; return q.bar ? { type: 'bar', name: q.name, data: q.data, stack: q.stack, itemStyle: { color: col, borderRadius: q.stack ? 0 : [3, 3, 0, 0] } }
        : { type: 'line', name: q.name, data: q.data, showSymbol: q.points || x.length < 3, symbolSize: 6, connectNulls: false, lineStyle: { width: q.width ?? 2, type: q.dash ?? 'solid', color: col }, itemStyle: { color: col }, areaStyle: q.area ? { color: col, opacity: .15 } : undefined, ...(i === 0 && marks?.length ? { markArea: { silent: true, itemStyle: { color: c.flag }, data: marks.map((m) => [{ xAxis: m.from }, { xAxis: m.to }]) } } : {}) } }) })} />
}

export const srcColor = (c: Colors, s: Source) => c[s]
export const DASH: Record<Source, 'solid' | 'dashed' | 'dotted'> = { ground: 'dashed', nasa: 'dotted', nsrdb: 'solid' }
export function SourcePick({ value, onChange, allow = ['ground', 'nasa', 'nsrdb'], label = 'Data source' }: { value: Source; onChange: (s: Source) => void; allow?: Source[]; label?: string }) {
  return <fieldset className="seg"><legend>{label}</legend>{allow.map((s) => <label key={s}><input type="radio" name={label} checked={value === s} onChange={() => onChange(s)} /><span>{SRC[s]}</span></label>)}</fieldset>
}
export function Range({ onSet }: { onSet?: () => void }) {
  const { start, end, setRange } = useApp(), [a, setA] = useState(start), [b, setB] = useState(end), [k, setK] = useState(start + end)
  if (k !== start + end) { setK(start + end); setA(start); setB(end) }
  return <form className="row range" onSubmit={(e) => { e.preventDefault(); if (a <= b) { setRange(a, b); onSet?.() } }}><label>From<input type="date" value={a} min="2019-01-01" max="2023-10-31" onChange={(e) => setA(e.target.value)} required /></label><label>To<input type="date" value={b} min="2019-01-01" max="2023-10-31" onChange={(e) => setB(e.target.value)} required /></label><button disabled={a > b || (a === start && b === end)}>Apply</button></form>
}
export function NumField({ label, value, set, step = 'any', min, max, unit, width }: { label: string; value: string | number; set: (v: string) => void; step?: number | 'any'; min?: number; max?: number; unit?: string; width?: number }) {
  return <label style={width ? { width } : undefined}>{label}{unit && `, ${unit}`}<input type="number" value={value} step={step} min={min} max={max} onChange={(e) => set(e.target.value)} /></label>
}
export function Slide({ label, value, set, min, max, step = 1, unit = '' }: { label: string; value: number; set: (v: number) => void; min: number; max: number; step?: number; unit?: string }) {
  return <label className="slide"><span>{label} <b>{num(value, step < 1 ? (step < .1 ? 2 : 1) : 0)}{unit && ` ${unit}`}</b></span><input type="range" aria-label={label} min={min} max={max} step={step} value={value} onChange={(e) => set(Number(e.target.value))} /></label>
}
export const pct = (x: number | null | undefined, d = 1) => x == null ? 'Unavailable' : `${num(x, d)}%`
export function Job({ id, onDone, children }: { id: string; onDone?: () => void; children?: ReactNode }) {
  const q = useApi(`/jobs/${id}`, { every: 700 }), j = q.data, live = j && ['queued', 'running'].includes(j.status), told = useRef(false)
  const stop = useSend<void>(() => ({ path: `/jobs/${id}/cancel` })), again = useSend<void>(() => ({ path: `/jobs/${id}/retry` }), () => { told.current = false })
  useEffect(() => { if (j && !live && !told.current) { told.current = true; onDone?.() } }, [j, live, onDone])
  if (!j) return <Loading what="Starting" />
  return <div className="job" role="status"><div className="head"><b>{j.stage}</b><span className={`badge ${j.status === 'failed' ? 'scenario' : j.status === 'succeeded' ? 'connected' : 'replay'}`}>{j.status}</span></div><progress max={100} value={j.progress} aria-label="Progress" />{j.error && <p className="err">{j.error}</p>}
    <div className="row">{live && <button onClick={() => stop.mutate()} disabled={stop.isPending}>Stop</button>}{['failed', 'cancelled'].includes(j.status) && <button onClick={() => again.mutate()}>Retry</button>}{children}</div><details><summary>Log</summary><pre>{j.log.slice(-60).join('\n')}</pre></details></div>
}
