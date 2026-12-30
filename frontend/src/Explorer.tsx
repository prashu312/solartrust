import { useMutation, useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api, type History, type Plant } from './api'
import type { Go } from './legacy'
import { Carpet, type Layer } from './Carpet'
import { axis, base, Chart } from './Chart'
import { useColors } from './theme'
import { day, num } from './util'

const shift = (d: string, n: number) => new Date(Date.parse(d + 'T00:00Z') + n * 864e5).toISOString().slice(0, 10)
export function Explorer({ plant, go }: { plant: Plant; go: Go }) {
  const c = useColors()
  const q = useQuery({ queryKey: ['history', plant.id, plant.version], queryFn: () => api<History>(`/plants/${plant.id}/history`), staleTime: Infinity })
  const [layer, setLayer] = useState<Layer>('measured'), [pick, setPick] = useState<number | null>(null), [low, setLow] = useState('50')
  const h = q.data
  const run = useMutation({ mutationFn: (i: number) => { const a = shift(h!.days[i], -5), b = shift(h!.days[i], 5), f = h!.days[0], z = h!.days[h!.days.length - 1]
    return api<{ run_id: string }>('/runs', { body: { plant_id: plant.id, start: a < f ? f : a, end: b > z ? z : b, mode: plant.demo ? 'replay' : 'connected' } }) }, onSuccess: (r) => go('overview', r.run_id) })
  const d = useMemo(() => {
    if (!h) return null
    const ratio = h.days.map((_, i) => { const p = h.daily.physics_kwh[i], m = h.daily.measured_kwh[i]; return p && p > 0 && m != null && (h.daily.coverage_pct[i] ?? 0) >= 90 ? m / p * 100 : null })
    const med = ratio.map((_, i) => { const w = ratio.slice(Math.max(0, i - 15), i + 16).filter((x): x is number => x != null).sort((x, y) => x - y); return w.length > 5 ? w[Math.floor(w.length / 2)] : null })
    const mo = new Map<string, [number, number]>()
    h.days.forEach((x, i) => { const k = x.slice(0, 7), v = mo.get(k) ?? [0, 0]; mo.set(k, [v[0] + (h.daily.measured_kwh[i] ?? 0) / 1000, v[1] + (h.daily.physics_kwh[i] ?? 0) / 1000]) })
    return { ratio, med, mo }
  }, [h])
  const o1 = useMemo(() => h && d && ({ ...base(c), grid: { left: 52, right: 14, top: 36, bottom: 60 }, xAxis: { type: 'category', data: h.days, ...axis(c), axisLabel: { color: c.mute, formatter: (x: string) => day(x).slice(-8), hideOverlap: true }, splitLine: { show: false } },
    yAxis: { type: 'value', max: 150, ...axis(c, '%') }, dataZoom: [{ type: 'slider', height: 20, bottom: 8, borderColor: c.rule, labelFormatter: '' }], tooltip: { ...base(c).tooltip, trigger: 'axis', valueFormatter: (v: unknown) => v == null ? 'not comparable' : `${num(v as number, 1)}%` },
    series: [{ type: 'scatter', name: 'One day', data: d.ratio, symbolSize: 5, itemStyle: { color: c.physics, opacity: 0.55 } }, { type: 'line', name: '31-day median', data: d.med, showSymbol: false, symbol: 'none', lineStyle: { width: 3, color: c.measured }, itemStyle: { color: c.measured } }] }), [h, d, c])
  const o2 = useMemo(() => d && ({ ...base(c), grid: { left: 52, right: 14, top: 36, bottom: 30 }, tooltip: { ...base(c).tooltip, trigger: 'axis', valueFormatter: (v: unknown) => `${num(v as number, 1)} MWh` }, xAxis: { type: 'category', data: [...d.mo.keys()], ...axis(c), splitLine: { show: false } }, yAxis: { type: 'value', ...axis(c, 'MWh') },
    series: [{ type: 'bar', name: 'Measured', data: [...d.mo.values()].map((v) => v[0]), itemStyle: { color: c.sun, borderRadius: [3, 3, 0, 0] } }, { type: 'line', name: 'Physics estimate', data: [...d.mo.values()].map((v) => v[1]), symbolSize: 6, lineStyle: { width: 2, type: 'dashed', color: c.ml }, itemStyle: { color: c.ml } }] }), [d, c])
  const o3 = useMemo(() => h && ({ ...base(c), grid: { left: 58, right: 20, top: 36, bottom: 46 }, xAxis: { type: 'value', ...axis(c, 'Sunlight, kWh/m²'), nameLocation: 'middle', nameGap: 28 }, yAxis: { type: 'value', ...axis(c, 'kWh') },
    tooltip: { ...base(c).tooltip, trigger: 'item', formatter: (p: { dataIndex: number }) => `<b>${day(h.days[p.dataIndex])}</b><br>${num(h.daily.sun_kwh_m2[p.dataIndex], 2)} kWh/m²<br>${num(h.daily.measured_kwh[p.dataIndex])} kWh measured` },
    series: [{ type: 'scatter', name: 'One day (select to inspect)', data: h.days.map((_, i) => [h.daily.sun_kwh_m2[i], h.daily.measured_kwh[i]]), symbolSize: 7, itemStyle: { color: c.sun, opacity: 0.5 } }] }), [h, c])
  if (!h || !d) return <div className="loading" role="status">{q.isError ? <p className="err" role="alert">{q.error.message}</p> : 'Loading the whole record'}</div>
  const lowDays = d.ratio.map((x, i) => [x, i] as const).filter(([x]) => x != null && x < (Number(low) || 0))
  return <>
    <section className="panel"><div className="head"><div><h1>The whole record</h1><p className="note">{h.name}, {num(h.days.length)} days</p></div>
      <fieldset className="seg"><legend>Show</legend>{(['measured', 'physics', 'sunlight'] as const).map((x) => <label key={x}><input type="radio" name="layer" checked={layer === x} onChange={() => setLayer(x)} /><span>{{ measured: 'Measured', physics: 'Expected', sunlight: 'Sunlight' }[x]}</span></label>)}</fieldset></div>
      <Carpet h={h} layer={layer} height={340} onPick={setPick} picked={pick} caption="Select a day to inspect it. Grey means no reading." />
      {pick != null && <div className="picked"><p><b>{day(h.days[pick])}</b>: measured {num(h.daily.measured_kwh[pick])} kWh, physics expected {num(h.daily.physics_kwh[pick])} kWh, sunlight {num(h.daily.sun_kwh_m2[pick], 2)} kWh/m²{h.role[pick] && `, ${h.role[pick]} period`}.</p>
        <button className="primary" disabled={run.isPending} onClick={() => run.mutate(pick)}>Assess the days around it</button></div>}
      {run.isError && <p className="err" role="alert">{run.error.message}</p>}</section>
    <section className="panel"><h2>Measured as a share of the physics estimate</h2><p className="note">A slow slide suggests soiling or ageing. A step suggests equipment. The chart alone proves neither.</p><Chart option={o1!} height={320} label="Daily measured output as a percentage of the physics estimate, with a 31-day median" onClick={(p) => setPick(p.dataIndex)} /></section>
    <div className="two even"><section className="panel"><h2>Energy by month</h2><Chart option={o2!} height={300} label="Measured and expected energy by month" /></section>
      <section className="panel"><h2>Sunlight against output</h2><Chart option={o3!} height={300} label="Daily sunlight against daily measured energy" onClick={(p) => setPick(p.dataIndex)} /></section></div>
    <section className="panel"><div className="head"><h2>{lowDays.length} days below {low || 0}% of physics</h2><label>Threshold, %<input type="number" min={1} max={120} value={low} onChange={(e) => setLow(e.target.value)} style={{ width: 100 }} /></label></div>
      <div className="chips">{lowDays.slice(0, 60).map(([x, i]) => <button key={i} onClick={() => { setPick(i); document.getElementById('main')?.scrollIntoView() }}>{day(h.days[i])} <span>{num(x)}%</span></button>)}</div>{lowDays.length > 60 && <p className="note">First 60 shown. Download the dataset for all days.</p>}</section>
  </>
}
