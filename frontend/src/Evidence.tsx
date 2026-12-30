import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { type Answer, api, type Run, type Trace } from './api'
import { fromWall, num, wallString, when, words } from './util'

export function Evidence({ run, at, setAt }: { run: Run; at: number | null; setAt: (ms: number) => void }) {
  const tz = run.timezone, r = run.result!, step = r.interval_minutes * 60000
  const first = fromWall(`${run.start}T00:00`, tz), last = fromWall(`${run.end}T23:30`, tz)
  const ms = at ?? (r.events[0] ? Date.parse(r.events[0].start) : fromWall(`${run.start}T12:00`, tz))
  const t = useQuery({ queryKey: ['trace', run.id, ms], queryFn: () => api<Trace>(`/runs/${run.id}/interval?at=${new Date(ms).toISOString()}`), placeholderData: (p) => p })
  const go = (x: number) => setAt(Math.min(last, Math.max(first, x)))
  const d = t.data, v = d?.values as Record<string, number | null> | undefined
  const k = (x: number | null | undefined, n = 1) => x == null ? 'no value' : num(x, n)
  return <div className="two">
    <section className="panel"><h2>Inspect one interval</h2>
      <div className="row"><label>Interval start, plant local time<input type="datetime-local" step={step / 1000} min={`${run.start}T00:00`} max={`${run.end}T23:59`} value={wallString(ms, tz)} onChange={(e) => e.target.value && go(fromWall(e.target.value.slice(0, 16), tz))} /></label>
        <button onClick={() => go(ms - step)}>Previous</button><button onClick={() => go(ms + step)}>Next</button></div>
      {t.isError && <p className="err" role="alert">{t.error.message}</p>}
      {d && v && <>
        <p className="lead">{when(d.start, tz)}, {d.interval_minutes} minutes. Status: {words(String(d.values.status)).toLowerCase()}.</p>
        {d.scenario_changes.length > 0 && <p className="banner">The scenario changed this interval ({d.scenario_changes.map((c) => c.kind + (c.percent ? ` ${c.percent}%` : '')).join(', ')}). The source rows below are the originals.</p>}
        <h2>From sunlight to expected power</h2>
        <ol className="steps">
          <li><span>Sunlight on a flat surface (GHI)</span><b>{k(v.ghi, 0)} W/m²</b><span className="eq">Average over the interval. Direct {k(v.dni, 0)}, diffuse {k(v.dhi, 0)} W/m²{v.clearsky_ghi != null && <>; a cloudless sky would give {k(v.clearsky_ghi, 0)}</>}</span></li>
          <li><span>Sun position at the midpoint</span><b>{k(v.elevation)}° up</b><span className="eq">Azimuth {k(v.sun_azimuth, 0)}°, angle to panels {k(v.aoi, 0)}°</span></li>
          <li><span>Sunlight on the tilted panels</span><b>{k(v.poa_global, 0)} W/m²</b><span className="eq">Direct {k(v.poa_direct, 0)} + diffuse and ground-reflected {k(v.poa_diffuse, 0)}; {k(v.poa_effective, 0)} after glass reflection</span></li>
          <li><span>Panel temperature</span><b>{k(v.cell_temp)} °C</b><span className="eq">Air {k(v.temp_air)} °C, wind {k(v.wind_speed)} m/s</span></li>
          <li><span>DC power before losses</span><b>{k(v.dc_before_loss_kw)} kW</b><span className="eq">{k(v.poa_effective, 0)} ÷ 1000 × {d.dc_kwp} kWp × (1 − {Math.abs(d.gamma_pdc)} × ({k(v.cell_temp)} − 25))</span></li>
          <li><span>DC power after losses</span><b>{k(v.dc_kw)} kW</b><span className="eq">× (1 − {num(d.total_loss_pct, 1)}%)</span></li>
          <li><span>Physics estimate, AC</span><b>{k(v.physics_kw)} kW</b><span className="eq">Inverter efficiency curve at {d.inverter_efficiency * 100}% nominal, limited to {d.ac_limit_kw} kW</span></li>
          {v.ml_kw != null && <li><span>Learned estimate, AC</span><b>{k(v.ml_kw)} kW</b><span className="eq">Correction {num(v.ml_kw - (v.physics_kw ?? 0), 1)} kW; 90% range {k(v.ml_lo, 0)} to {k(v.ml_hi, 0)} kW</span></li>}
          <li><span>Measured, AC</span><b>{k(v.measured_kw)} kW</b><span className="eq">{v.measured_kw == null ? 'Excluded from comparisons' : `× ${d.interval_minutes / 60} h = ${num(v.measured_kw * d.interval_minutes / 60, 1)} kWh`}</span></li>
        </ol>
        <h2>Source rows</h2>
        <div className="scroll"><table><thead><tr><th>Meter, snapshot {d.meter_snapshot}</th><th>File row</th><th>Status</th><th className="n">kW</th></tr></thead><tbody>
          {d.source_meter.length ? d.source_meter.map((m) => <tr key={m.start}><td>{when(m.start, tz)}</td><td>{m.source_row}</td><td>{m.status}</td><td className="n">{num(m.kw, 2)}</td></tr>) : <tr><td colSpan={4}>No meter reading exists for this interval.</td></tr>}</tbody></table></div>
        <div className="scroll"><table><thead><tr><th>Weather, snapshot {d.weather_snapshot}</th><th className="n">GHI</th><th className="n">DNI</th><th className="n">DHI</th><th className="n">Air °C</th></tr></thead><tbody>
          {d.source_weather.length ? d.source_weather.map((w) => <tr key={String(w.start)}><td>{when(String(w.start), tz)}</td>{(['ghi', 'dni', 'dhi', 'temp_air'] as const).map((c) => <td className="n" key={c}>{w[c] == null ? 'none' : num(w[c] as number, 1)}</td>)}</tr>) : <tr><td colSpan={5}>No weather value exists for this interval.</td></tr>}</tbody></table></div></>}
    </section>
    <div style={{ display: 'grid', gap: 20, alignContent: 'start' }}>
      <Ask run={run} ms={ms} go={go} />
      <section className="panel"><h2>Review events</h2>
        {r.events.length ? r.events.map((e) => <article key={e.rank}><h3><button className="link" onClick={() => go(Date.parse(e.start))}>{when(e.start, tz)} to {when(e.end, tz)}</button></h3>
          <p>{words(e.flag)} for {e.intervals} valid intervals. Gap {num(e.gap_kwh)} kWh{e.gap_low_kwh != null && `, 90% bounds ${num(e.gap_low_kwh)} to ${num(e.gap_high_kwh)}`}.</p><p className="note">Next check: {e.next_check}</p></article>) : <p>None in this window.</p>}
        {r.sensor_gaps.length > 0 && <><h3>Daylight gaps in the meter feed</h3>{r.sensor_gaps.map((g) => <p key={g.start}><button className="link" onClick={() => go(Date.parse(g.start))}>{when(g.start, tz)}</button>, {g.intervals} intervals, {g.reason}</p>)}</>}
      </section>
      <section className="panel"><h2>Quality and assumptions</h2>
        <table><tbody>{Object.entries(r.quality.status_counts).map(([a, n]) => <tr key={a}><th scope="row">Daylight, {words(a).toLowerCase()}</th><td className="n">{n}</td></tr>)}
          <tr><th scope="row">Measured zero in good light</th><td className="n">{r.quality.measured_daytime_zero}</td></tr>
          <tr><th scope="row">Rows rejected at import</th><td className="n">{run.feeds.meter.rejected_count}</td></tr>
          {Object.entries(run.plant.losses).map(([a, n]) => <tr key={a}><th scope="row">Assumed loss, {a === 'lid' ? 'light-induced degradation' : a}</th><td className="n">{n}%</td></tr>)}</tbody></table>
        {[run.feeds.meter, run.feeds.weather].map((f) => <details key={f.kind}><summary>{words(f.kind)} provenance</summary><p>{f.time_convention}</p>{f.measurement_boundary && <p>{f.measurement_boundary}</p>}<p>{f.citation}</p><p className="note">SHA-256 <code>{f.sha256}</code></p></details>)}
        {run.plant.ac_limit_note && <details><summary>AC limit basis</summary><p>{run.plant.ac_limit_note}</p></details>}
      </section>
    </div>
  </div>
}

function Ask({ run, ms, go }: { run: Run; ms: number; go: (ms: number) => void }) {
  const [q, setQ] = useState('')
  const ex = useQuery({ queryKey: ['examples'], queryFn: () => api<string[]>('/assistant/examples') })
  const a = useMutation({ mutationFn: (text: string) => api<Answer>(`/runs/${run.id}/questions`, { body: { question: text, day: /this day/i.test(text) ? wallString(ms, run.timezone).slice(0, 10) : null } }) })
  const ask = (text: string) => { setQ(text); a.mutate(text) }
  return <section className="panel"><h2>Ask about this evidence</h2>
    <form className="row" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 1) a.mutate(q) }}><label style={{ flex: '1 1 220px' }}>Question<input value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} /></label><button className="primary" disabled={a.isPending}>Ask</button></form>
    <div className="row" style={{ gap: '6px 16px' }}>{ex.data?.map((x) => <button className="link" key={x} onClick={() => ask(x)}>{x}</button>)}</div>
    <div aria-live="polite">{a.isError && <p className="err">{a.error.message}</p>}
      {a.data && <div className="answer"><p>{a.data.answer}</p>{a.data.citations.map((c) => <p className="note" key={c.label}>{c.start ? <button className="link" onClick={() => go(Date.parse(c.start!))}>{c.label}: {when(c.start, run.timezone)}{c.end && ` to ${when(c.end, run.timezone)}`}</button> : c.label}</p>)}<p className="note">{a.data.method}.</p></div>}</div>
  </section>
}
