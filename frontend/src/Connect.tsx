import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api, type Feed, type Feeds, type Plant, type PlantSpec, type Preview, type Refresh } from './api'
import { age, day, num, wallString, when } from './util'

export const BLANK: PlantSpec = { name: '', latitude: 12.97, longitude: 77.59, timezone: 'Asia/Kolkata', dc_kwp: 100, ac_limit_kw: 80, tilt: 13, azimuth: 180, mounting: 'roof_tilted', tariff: null, currency: 'INR' }

export function Connect({ plant, open, onPlant }: { plant: Plant; open: (id: string, t?: string) => void; onPlant: (id: number) => void }) {
  const [form, setForm] = useState<'none' | 'new' | 'edit'>('none')
  return <>
    <section className="panel"><div className="head"><h1>{plant.name}</h1><div className="row"><button onClick={() => setForm('new')}>Add a plant</button><button onClick={() => setForm('edit')} disabled={plant.demo}>Edit this plant</button></div></div>
      {plant.demo && <p>This is a read-only demonstration case. Add your own plant to import readings or connect feeds.</p>}
      {form !== 'none' && <PlantForm key={form + plant.id} initial={form === 'edit' ? plant : BLANK} id={form === 'edit' ? plant.id : null} done={(id) => { setForm('none'); if (id) onPlant(id) }} />}</section>
    {!plant.demo && <FeedsPanel key={plant.id} plant={plant} open={open} />}
    <section className="panel"><h2>Sample files</h2><p>Synthetic examples for the import checks.</p><ul style={{ margin: 0, paddingLeft: 20 }}>{[['valid_power.csv', 'accepted, mean power'], ['valid_energy.csv', 'accepted, energy per interval'], ['cumulative_register_with_reset.csv', 'needs explicit conversion'], ['invalid_mixed_units.csv', 'rejected, two units'], ['invalid_rows.csv', 'some rows rejected']].map(([f, t]) =>
      <li key={f}><a href={`/api/v1/samples/${f}`} download>{f}</a>: {t}</li>)}</ul></section>
  </>
}

export function PlantForm({ initial, id, done }: { initial: PlantSpec; id: number | null; done: (id?: number) => void }) {
  const qc = useQueryClient()
  const opts = useQuery({ queryKey: ['options'], queryFn: () => api<{ mounting: Record<string, string> }>('/options') })
  const save = useMutation({ mutationFn: (b: object) => api<Plant>(id ? `/plants/${id}` : '/plants', { method: id ? 'PUT' : 'POST', body: b }), onSuccess: async (p) => { await qc.invalidateQueries({ queryKey: ['plants'] }); done(p.id) } })
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget), s = (k: string) => String(f.get(k) ?? '').trim(), n = (k: string) => s(k) === '' ? null : Number(s(k))
    const losses = Object.fromEntries(LOSS.map(([k]) => [k, n(`loss_${k}`) ?? 0]))
    save.mutate({ name: s('name'), timezone: s('timezone'), mounting: s('mounting'), currency: s('currency').toUpperCase(), losses,
      ...Object.fromEntries(['latitude', 'longitude', 'dc_kwp', 'ac_limit_kw', 'tilt', 'azimuth', 'tariff', 'module_count', 'module_watts', 'installation_cost'].map((k) => [k, n(k)])), gamma_pdc: n('gamma_pdc') ?? -0.0044, inverter_efficiency: n('inverter_efficiency') ?? 0.96,
      ...Object.fromEntries(['installed_on', 'module_manufacturer', 'module_model', 'inverter_manufacturer', 'inverter_model'].map((k) => [k, s(k) || null])) })
  }
  const F = ({ k, l, ...p }: { k: keyof PlantSpec; l: string; min?: number; max?: number; text?: boolean; optional?: boolean }) =>
    <label>{l}<input name={k} type={p.text ? 'text' : 'number'} step="any" min={p.min} max={p.max} defaultValue={String(initial[k] ?? '')} required={!p.optional} /></label>
  return <form onSubmit={submit} style={{ display: 'grid', gap: 14 }}>
    <div className="fields">{F({ k: 'name', l: 'Plant name', text: true })}{F({ k: 'latitude', l: 'Latitude', min: -66, max: 66 })}{F({ k: 'longitude', l: 'Longitude', min: -180, max: 180 })}{F({ k: 'timezone', l: 'Timezone (IANA)', text: true })}
      {F({ k: 'dc_kwp', l: 'Panel size, kWp DC', min: 0 })}{F({ k: 'ac_limit_kw', l: 'Inverter limit, kW AC', min: 0 })}{F({ k: 'tilt', l: 'Tilt, degrees', min: 0, max: 90 })}{F({ k: 'azimuth', l: 'Azimuth from north, degrees', min: 0, max: 359.9 })}
      <label>Mounting<select name="mounting" defaultValue={initial.mounting} key={opts.data ? 'y' : 'n'}>{Object.entries(opts.data?.mounting ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      {F({ k: 'tariff', l: 'Tariff per kWh (optional)', min: 0, optional: true })}{F({ k: 'currency', l: 'Currency code', text: true })}</div>
    <details><summary>Equipment details (optional)</summary><div className="fields" style={{ marginTop: 10 }}>{F({ k: 'module_manufacturer', l: 'Module maker', text: true, optional: true })}{F({ k: 'module_model', l: 'Module model', text: true, optional: true })}{F({ k: 'module_count', l: 'Number of modules', min: 1, optional: true })}{F({ k: 'module_watts', l: 'Module rating, W', min: 1, optional: true })}
      {F({ k: 'gamma_pdc', l: 'Power change per °C (fraction)', min: -0.01, max: 0, optional: true })}{F({ k: 'inverter_manufacturer', l: 'Inverter maker', text: true, optional: true })}{F({ k: 'inverter_model', l: 'Inverter model', text: true, optional: true })}{F({ k: 'inverter_efficiency', l: 'Inverter efficiency (0 to 1)', min: 0.7, max: 1, optional: true })}
      <label>Installed on<input type="date" name="installed_on" defaultValue={initial.installed_on ?? ''} /></label>{F({ k: 'installation_cost', l: 'Installation cost', min: 0, optional: true })}</div></details>
    <details><summary>Loss assumptions, percent</summary><div className="fields" style={{ marginTop: 10 }}>{LOSS.map(([k, l, v]) => <label key={k}>{l}<input name={`loss_${k}`} type="number" step="any" min={0} max={50} defaultValue={initial.losses?.[k] ?? v} required /></label>)}</div></details>
    {save.isError && <p className="err" role="alert">{save.error.message}</p>}
    <div className="row"><button className="primary" disabled={save.isPending}>Save plant</button><button type="button" onClick={() => done()}>Cancel</button></div></form>
}
const LOSS: [string, string, number][] = [['soiling', 'Soiling', 2], ['shading', 'Shading', 1], ['mismatch', 'Mismatch', 2], ['wiring', 'Wiring', 2], ['connections', 'Connections', 0.5], ['lid', 'Light-induced degradation', 1.5], ['nameplate', 'Nameplate', 1], ['availability', 'Availability', 0]]

function FeedLine({ f, name, tz }: { f: Feed | null; name: string; tz: string }) {
  return <tr><th scope="row">{name}</th><td>{f ? <>{f.source}<br /><span className="note">{f.evidence_type}. {f.attribution_url && <a href={f.attribution_url} target="_blank" rel="noreferrer">{f.citation}</a>}</span></> : 'Nothing yet'}</td><td>{f && <>{when(f.observed_start, tz)}<br />to {when(f.observed_end, tz)}</>}</td><td>{f && when(f.retrieved_at, tz)}</td><td>{f && age(f.age_seconds)}</td></tr>
}

function FeedsPanel({ plant, open }: { plant: Plant; open: (id: string, t?: string) => void }) {
  const qc = useQueryClient(), tz = plant.timezone
  const feeds = useQuery({ queryKey: ['feeds', plant.id], queryFn: () => api<Feeds>(`/plants/${plant.id}/feeds`) })
  const again = () => qc.invalidateQueries({ queryKey: ['feeds', plant.id] })
  const [days, setDays] = useState('7')
  const wx = useMutation({ mutationFn: () => api<Refresh>(`/plants/${plant.id}/weather/refresh?past_days=${days}`, { method: 'POST' }), onSuccess: again })
  const inv = useMutation({ mutationFn: () => api<Refresh>(`/plants/${plant.id}/inverter/refresh`, { method: 'POST' }), onSuccess: again })
  const o = feeds.data?.overlap
  const run = useMutation({ mutationFn: () => {
    const a = wallString(Date.parse(o!.start), tz).slice(0, 10), b = wallString(Date.parse(o!.end) - 1, tz).slice(0, 10)
    return api<{ run_id: string }>('/runs', { body: { plant_id: plant.id, start: a, end: b, mode: 'connected' } })
  }, onSuccess: (x) => open(x.run_id, 'overview') })
  const today = new Date().toISOString().slice(0, 10), [ha, setHa] = useState(''), [hb, setHb] = useState('')
  const past = useMutation({ mutationFn: () => api<Refresh>(`/plants/${plant.id}/weather/history`, { body: { start: ha, end: hb } }), onSuccess: again })
  const outcome = (r?: Refresh) => r && (r.error ? <p className="banner warn" role="status">{r.error.message} {r.outcome === 'using_cache' ? `Still using the snapshot retrieved ${when(r.feed!.retrieved_at, tz)}.` : 'No earlier snapshot exists.'}</p> : <p className="good" role="status">Updated to {when(r.feed!.observed_end, tz)}.</p>)
  return <>
    <section className="panel"><h2>Feeds</h2>{feeds.isError && <p className="err" role="alert">{feeds.error.message}</p>}
      <div className="scroll"><table><thead><tr><th>Feed</th><th>Source</th><th>Observed</th><th>Retrieved</th><th>Age of last value</th></tr></thead><tbody><FeedLine f={feeds.data?.meter ?? null} name="Meter" tz={tz} /><FeedLine f={feeds.data?.weather ?? null} name="Weather" tz={tz} />
        <tr><th scope="row">Inverter</th><td colSpan={4}><b>{feeds.data?.inverter.label}</b><br /><span className="note">{feeds.data?.inverter.detail}</span></td></tr></tbody></table></div>
      <div className="row"><label>Days of weather<input type="number" min={1} max={92} value={days} onChange={(e) => setDays(e.target.value)} style={{ width: 110 }} /></label><button onClick={() => wx.mutate()} disabled={wx.isPending}>{wx.isPending ? 'Fetching weather' : 'Refresh weather'}</button>
        <button onClick={() => inv.mutate()} disabled={inv.isPending || feeds.data?.inverter.state === 'not_connected'}>Refresh inverter</button></div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); past.mutate() }}><label>Past weather from<input type="date" value={ha} max={today} onChange={(e) => setHa(e.target.value)} required /></label><label>to<input type="date" value={hb} max={today} onChange={(e) => setHb(e.target.value)} required /></label><button disabled={past.isPending}>{past.isPending ? 'Fetching past weather' : 'Fetch past weather'}</button><span className="note">Up to 800 days, for research on older readings</span></form>
      {outcome(past.data)}{past.isError && <p className="err" role="alert">{past.error.message}</p>}
      {outcome(wx.data)}{outcome(inv.data)}{(wx.isError || inv.isError) && <p className="err" role="alert">{(wx.error ?? inv.error)?.message}</p>}
      {o ? <div className="row"><button className="primary" onClick={() => run.mutate()} disabled={run.isPending}>Run assessment</button><span>Common window: {when(o.start, tz)} to {when(o.end, tz)}</span></div> : feeds.data?.reason && <p className="banner warn">{feeds.data.reason}</p>}
      {run.isError && <p className="err" role="alert">{run.error.message}</p>}</section>
    <Import plant={plant} saved={again} /></>
}

function Import({ plant, saved }: { plant: Plant; saved: () => void }) {
  const [file, setFile] = useState<File | null>(null), [cols, setCols] = useState<string[]>([]), [ts, setTs] = useState(''), [val, setVal] = useState(''), [unit, setUnit] = useState('ac_power_kw'), [ivl, setIvl] = useState('')
  const [conv, setConv] = useState('start'), [mins, setMins] = useState('15'), [naive, setNaive] = useState(false), [reg, setReg] = useState(false)
  const send = (path: string) => {
    const f = new FormData()
    f.set('file', file!)
    const m: Record<string, string> = {}
    if (ts && ts !== 'timestamp') m.timestamp = ts
    if (val && val !== unit) m[unit] = val
    if (ivl && ivl !== 'interval_minutes') m.interval_minutes = ivl
    f.set('mapping', JSON.stringify(m)); f.set('time_convention', conv); f.set('naive_local', String(naive)); f.set('convert_register', String(reg))
    if (!ivl) f.set('default_minutes', mins)
    return api(`/plants/${plant.id}/${path}`, { form: f })
  }
  const check = useMutation({ mutationFn: () => send('imports/validate') as Promise<Preview> })
  const save = useMutation({ mutationFn: () => send('imports') as Promise<{ created: boolean }>, onSuccess: saved })
  const touch = () => { check.reset(); save.reset() }
  async function pick(f: File | null) {
    setFile(f); touch()
    const head = f ? (await f.slice(0, 4000).text()).replace(/^\uFEFF/, '').split(/\r?\n/)[0].split(',').map((x) => x.trim()) : []
    setCols(head)
    setTs(head.find((h) => /time|date/i.test(h)) ?? '')
    const v = ['ac_power_kw', 'ac_energy_kwh', 'cumulative_kwh'].find((x) => head.includes(x))
    setVal(v ?? ''); if (v) setUnit(v)
    setIvl(head.includes('interval_minutes') ? 'interval_minutes' : '')
  }
  const Sel = (p: { l: string; v: string; set: (s: string) => void; none?: string }) => <label>{p.l}<select value={p.v} onChange={(e) => { p.set(e.target.value); touch() }}><option value="">{p.none ?? 'Choose a column'}</option>{cols.map((c) => <option key={c}>{c}</option>)}</select></label>
  const p = check.data
  return <section className="panel"><h2>Import meter readings</h2>
    <label>CSV file<input type="file" accept=".csv,text/csv" onChange={(e) => void pick(e.target.files?.[0] ?? null)} /></label>
    {file && <><div className="fields">{Sel({ l: 'Timestamp column', v: ts, set: setTs })}{Sel({ l: 'Reading column', v: val, set: setVal })}
      <label>Reading is<select value={unit} onChange={(e) => { setUnit(e.target.value); touch() }}><option value="ac_power_kw">Mean power, kW</option><option value="ac_energy_kwh">Energy per interval, kWh</option><option value="cumulative_kwh">Cumulative register, kWh</option></select></label>
      {Sel({ l: 'Interval column', v: ivl, set: setIvl, none: 'Same for every row' })}
      {!ivl && <label>Interval, minutes<select value={mins} onChange={(e) => { setMins(e.target.value); touch() }}>{[5, 10, 15, 30, 60].map((x) => <option key={x}>{x}</option>)}</select></label>}
      <label>Timestamps mark<select value={conv} onChange={(e) => { setConv(e.target.value); touch() }}><option value="start">Interval start</option><option value="end">Interval end</option></select></label></div>
      <label className="check"><input type="checkbox" checked={naive} onChange={(e) => { setNaive(e.target.checked); touch() }} /> Timestamps have no UTC offset; read them as {plant.timezone}</label>
      {unit === 'cumulative_kwh' && <label className="check"><input type="checkbox" checked={reg} onChange={(e) => { setReg(e.target.checked); touch() }} /> Convert cumulative register</label>}
      <div className="row"><button onClick={() => check.mutate()} disabled={check.isPending}>Check file</button><button className="primary" onClick={() => save.mutate()} disabled={!p || save.isPending || save.isSuccess}>Save accepted rows</button></div></>}
    {(check.isError || save.isError) && <p className="err" role="alert">{(check.error ?? save.error)?.message}</p>}
    {save.isSuccess && <p className="good" role="status">{save.data.created ? 'Readings saved as a new snapshot.' : 'This exact file is already saved.'}</p>}
    {p && <div aria-live="polite" style={{ display: 'grid', gap: 10 }}><p className="lead">{num(p.accepted)} of {num(p.total_rows)} rows accepted, {num(p.rejected)} rejected{p.implausible > 0 && `, ${p.implausible} implausible`}. {num(p.energy_kwh, 1)} kWh from {when(p.start, plant.timezone)} to {when(p.end, plant.timezone)}.</p>
      {p.notes.map((n) => <p key={n}>{n}</p>)}
      <div className="scroll"><table><thead><tr><th>File row</th><th>Timestamp</th><th>Reading</th><th>Result</th></tr></thead><tbody>
        {p.rejected_rows.map((r) => <tr key={`r${r.row}`}><td>{r.row}</td><td>{r.timestamp}</td><td>{r.value || 'blank'}</td><td className="err">Rejected: {r.reason}</td></tr>)}
        {p.sample.map((r) => <tr key={r.source_row}><td>{r.source_row}</td><td>{when(r.timestamp, plant.timezone)}</td><td>{num(r.kw, 2)} kW</td><td>{r.status === 'ok' ? 'Accepted' : 'Kept, flagged implausible'}</td></tr>)}</tbody></table></div>
      {p.accepted > p.sample.length && <p className="note">First {p.sample.length} accepted rows shown.</p>}</div>}
    <p className="note">Provide either interval mean power or interval energy, never both. {day('2024-01-15')} style dates need the form 2024-01-15T10:00:00+05:30.</p>
  </section>
}
