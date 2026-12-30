import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api, type History, type Plant } from './api'
import type { Go } from './legacy'
import { Carpet } from './Carpet'
import { axis, base, Chart } from './Chart'
import { useColors } from './theme'
import { day, money, num } from './util'

export function Home({ plants, go }: { plants: Plant[]; go: Go }) {
  const plant = plants.find((p) => p.demo && !p.synthetic) ?? plants[0]
  const q = useQuery({ queryKey: ['history', plant.id, plant.version], queryFn: () => api<History>(`/plants/${plant.id}/history`), staleTime: Infinity })
  const h = q.data, l = h?.labels[0]
  return <div className="home">
    <section className="hero">
      <div className="hero-copy"><h1>Low solar output. Cloudy week, or broken plant?</h1>
        <p>A monthly total can&rsquo;t tell you. SolarTrust compares the meter with satellite sunlight for every half hour, so a real loss stands out from the weather.</p>
        <div className="row"><button className="primary" onClick={() => go('overview')}>Open an assessment</button><button onClick={() => go('experiments')}>Run an experiment</button></div></div>
      {h ? <Carpet h={h} layer="measured" height={300} onPick={() => go('history')} caption={`Real metered output, ${day(h.days[0])} to ${day(h.days[h.days.length - 1])}. Each column is one day. ${l ? 'The bracket marks a gap where output was zero while the sun was shining.' : ''}`} />
        : <div className="loading" role="status">{q.isError ? q.error.message : 'Drawing four years of readings'}</div>}
    </section>
    {h && l && <Cost h={h} plant={plant} go={go} />}
    <section className="band"><h2>Who this helps</h2><dl className="uses">
      <div><dt>Facilities manager</dt><dd>Decides whether low output is just weather or worth a site visit.</dd><dd><button className="link" onClick={() => go('overview')}>See an assessment</button></dd></div>
      <div><dt>Maintenance contractor</dt><dd>Sees which periods lost the most energy, and what to check first.</dd><dd><button className="link" onClick={() => go('evidence')}>Trace one reading</button></dd></div>
      <div><dt>Owner or finance officer</dt><dd>Gets an independent estimate of missing energy and its value, with a range.</dd><dd><button className="link" onClick={() => go('import')}>Add your plant</button></dd></div>
      <div><dt>Researcher or student</dt><dd>Tests detection rules and models on real, openly licensed data and can repeat every result.</dd><dd><button className="link" onClick={() => go('experiments')}>Open the lab</button></dd></div></dl></section>
  </div>
}

function Cost({ h, plant, go }: { h: History; plant: Plant; go: Go }) {
  const c = useColors(), l = h.labels[0], a = h.days.indexOf(l.start), b = h.days.indexOf(l.end)
  const lost = useMemo(() => h.days.slice(a, b + 1).map((_, i) => Math.max(0, (h.daily.ml_kwh[a + i] ?? h.daily.physics_kwh[a + i] ?? 0) - (h.daily.measured_kwh[a + i] ?? 0))), [h, a, b])
  const [n, setN] = useState(2), [tariff, setTariff] = useState(String(plant.tariff ?? 0.1))
  const sum = (x: number[]) => x.reduce((p, v) => p + v, 0), total = sum(lost), kept = total - sum(lost.slice(0, n)), t = Number(tariff) || 0
  const option = useMemo(() => ({ ...base(c), grid: { left: 62, right: 10, top: 34, bottom: 30 }, tooltip: { ...base(c).tooltip, trigger: 'axis', valueFormatter: (v: unknown) => v == null ? '' : `${num(v as number)} kWh` },
    xAxis: { type: 'category', data: h.days.slice(a, b + 1).map((d) => day(d).slice(0, -5)), ...axis(c), splitLine: { show: false } }, yAxis: { type: 'value', ...axis(c, 'kWh') },
    series: [{ type: 'bar', stack: 'x', name: 'Lost before anyone acts', data: lost.map((v, i) => i < n ? v : null), itemStyle: { color: c.physics, borderRadius: [3, 3, 0, 0] } },
      { type: 'bar', stack: 'x', name: 'Could have been kept', data: lost.map((v, i) => i < n ? null : v), itemStyle: { color: 'transparent', borderColor: c.sun, borderWidth: 2, borderType: 'dashed', borderRadius: [3, 3, 0, 0] } }] }), [c, h, a, b, lost, n])
  return <section className="band cost"><div><h2>What it costs not to notice</h2>
    <p>Between {day(l.start)} and {day(l.end)} this plant&rsquo;s output dropped to zero. The learned model puts the missing energy at {num(total)} kWh. Move the slider to see how much depends on when someone acts.</p>
    <label className="slide"><span>Fixed after <b>{n} {n === 1 ? 'day' : 'days'}</b></span><input type="range" min={1} max={lost.length} value={n} onChange={(e) => setN(Number(e.target.value))} /></label>
    <label>Value of energy, {plant.currency} per kWh<input inputMode="decimal" value={tariff} onChange={(e) => setTariff(e.target.value)} style={{ width: 120 }} /></label>
    <p className="saving" aria-live="polite">{num(kept)} kWh kept, worth {money(kept * t, plant.currency)}</p>
    <p className="note">An estimate, not a proven loss. It assumes that readings arrive daily and that the cause could be fixed that quickly; the data does not say what it was. {plant.tariff_note ?? ''}</p>
    <button onClick={() => { const r = plant.runs.find((x) => x.start <= l.start && x.end >= l.end); go('overview', r?.id) }}>Inspect this outage</button></div>
    <Chart option={option} height={330} label={`Estimated energy lost on each of ${lost.length} outage days`} /></section>
}
