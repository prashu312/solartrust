import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type Feed, type LiveCheck, type ModelTotals, type Plant, type Range, type Run, type Series } from './api'
import { GenerationCharts } from './charts'
import { age, day, money, num, RULES, signed, when, words } from './util'

const span = (x: Range, f: (v: number) => string) => x ? `${f(x[0])} to ${f(x[1])}` : 'Unavailable'

function headline(run: Run) {
  const r = run.result!, m = r.models[r.primary_model]!
  if (!r.quality.comparable_daylight) return 'The two feeds have no usable common interval in this window.'
  const g = m.relative_gap_pct
  const gap = g == null ? '' : Math.abs(g) < 0.5 ? 'about equal to' : `${num(Math.abs(g), 1)}% ${g > 0 ? 'below' : 'above'}`
  const est = r.primary_model === 'ml' ? 'learned' : 'physics'
  const e = r.events[0]
  return `Measured output was ${gap} the ${est} estimate. ` + (e ? `${r.events.length === 1 ? 'One period needs review; it' : `${r.events.length} periods need review; the largest`} starts ${when(e.start, run.timezone)}.` : 'No period met the review rule.')
}

export function TotalsTable({ run }: { run: Run }) {
  const { physics, ml } = run.result!.models, cur = run.financial.currency
  const ms: [string, ModelTotals][] = [['Physics estimate', physics], ...(ml ? [['Learned estimate', ml] as [string, ModelTotals]] : [])]
  const k = (v: number) => `${num(v)} kWh`
  const row = (n: string, f: (m: ModelTotals) => string, key = false) => <tr className={key ? 'key' : ''}><th scope="row">{n}</th>{ms.map(([a, m]) => <td className="n" key={a}>{f(m)}</td>)}</tr>
  return <div className="scroll"><table className="figure"><thead><tr><th>Same valid intervals</th>{ms.map(([a]) => <th className="n" key={a}>{a}</th>)}</tr></thead><tbody>
    {row('Measured energy', (m) => k(m.measured_kwh), true)}
    {row('Expected energy', (m) => k(m.expected_kwh), true)}
    {row('Expected, 90% range', (m) => span(m.expected_range_kwh, (v) => num(v)) + (m.expected_range_kwh ? ' kWh' : ''))}
    {row('Signed gap (expected minus measured)', (m) => `${signed(m.signed_gap_kwh)} kWh${m.relative_gap_pct == null ? '' : ` (${signed(m.relative_gap_pct, 1)}%)`}`)}
    {row('Estimated shortfall', (m) => k(m.shortfall_kwh))}
    {row('Estimated revenue exposure', (m) => money(m.revenue_exposure, cur), true)}
    {row('Exposure, 90% range', (m) => span(m.exposure_range, (v) => money(v, cur)))}
  </tbody></table></div>
}

function FeedRow({ f, name, tz }: { f: Feed; name: string; tz: string }) {
  return <tr><th scope="row">{name}</th><td>{f.source}<br /><span className="note">{f.evidence_type}</span></td><td>{when(f.observed_start, tz)}<br />to {when(f.observed_end, tz)}</td>
    <td>{when(f.retrieved_at, tz)}</td><td>{age(f.age_seconds)}</td><td>{f.licence_url ? <a href={f.licence_url} target="_blank" rel="noreferrer">{f.licence}</a> : f.licence ?? 'Not stated'}</td></tr>
}

export function Overview({ run, plant, open, inspect }: { run: Run; plant: Plant; open: (id: string) => void; inspect: (ms: number) => void }) {
  const r = run.result!, tz = run.timezone, q = r.quality
  const ts = useQuery({ queryKey: ['ts', run.id], queryFn: () => api<Series>(`/runs/${run.id}/timeseries`) })
  const [tariff, setTariff] = useState(String(run.financial.tariff ?? ''))
  const [seen, setSeen] = useState(run.id)
  if (seen !== run.id) { setSeen(run.id); setTariff(String(run.financial.tariff ?? '')) }
  const price = useMutation({ mutationFn: () => api<{ run_id: string }>(`/runs/${run.id}/tariff`, { body: { tariff: tariff === '' ? null : Number(tariff) } }), onSuccess: (x) => open(x.run_id) })
  const [from, setFrom] = useState(run.start), [to, setTo] = useState(run.end)
  const start = useMutation({ mutationFn: () => api<{ run_id: string }>('/runs', { body: { plant_id: run.plant_id, start: from, end: to, mode: run.mode === 'scenario' ? 'replay' : run.mode } }), onSuccess: (x) => open(x.run_id) })
  const live = useMutation({ mutationFn: () => api<LiveCheck>(`/live-weather-check?plant_id=${run.plant_id}`, { method: 'POST' }) })
  const badTariff = tariff !== '' && !(Number(tariff) >= 0 && Number(tariff) <= 1000)
  return <>
    <section className="panel">
      <div className="head"><h2 className="lead">{run.plant_name}</h2><span className={`badge ${run.mode}`}>{run.mode_label}</span></div>
      <p className="lead">{headline(run)}</p>
      <p className="note">{day(run.start)} to {day(run.end)}, plant local dates. {num(q.coverage_pct, 1)}% of daylight intervals compared. Screening evidence only: it does not show a cause or prove a loss.</p>
      {r.ml_suppressed_reason && <p className="banner warn" role="note">Learned estimate not shown. {r.ml_suppressed_reason}</p>}
      <div className="row"><a className="btn" href={`/api/v1/runs/${run.id}/report.pdf`} download>Download PDF report</a><a className="btn" href={`/api/v1/runs/${run.id}/intervals.csv`} download>Download interval CSV</a>
        <span className="note">Run <code>{run.id}</code></span></div>
    </section>
    <section className="panel">{ts.data ? <GenerationCharts ts={ts.data} result={r} onPick={inspect} /> : ts.isError ? <p className="err" role="alert">{ts.error.message}</p> : <div className="loading" role="status">Loading charts</div>}</section>
    <div className="two">
      <section className="panel"><h2>Energy and exposure</h2><TotalsTable run={run} />
        <form className="row" onSubmit={(e) => { e.preventDefault(); if (!badTariff) price.mutate() }}>
          <label>Tariff, {run.financial.currency} per kWh<input inputMode="decimal" value={tariff} onChange={(e) => setTariff(e.target.value.trim())} aria-invalid={badTariff} style={{ width: 130 }} /></label>
          <button disabled={price.isPending || badTariff}>Update tariff</button></form>
        {(badTariff || price.isError) && <p className="err" role="alert">{badTariff ? 'Enter a tariff from 0 to 1000.' : price.error?.message}</p>}
        <p className="note">{run.financial.tariff_note}{run.financial.tariff_note ? '. ' : ''}Exposure values generation, not billed export. Changing the tariff does not rerun either model.</p></section>
      <section className="panel"><h2>Periods to review</h2>
        {r.events.length ? <div className="scroll"><table><thead><tr><th>Period</th><th className="n">Gap</th></tr></thead><tbody>
          {r.events.slice(0, 8).map((e) => <tr key={e.rank}><td><button className="link" onClick={() => inspect(Date.parse(e.start))}>{when(e.start, tz)} to {when(e.end, tz)}</button><br />{words(e.flag)}, {num(e.daylight_hours, 1)} daylight hours</td>
            <td className="n">{num(e.gap_kwh)} kWh</td></tr>)}</tbody></table></div> : <p>None. An event needs {run.params.min_run} valid daylight intervals in a row below the lower bound.</p>}
        <h3>What other rules would raise</h3>
        <table><thead><tr><th>Rule</th><th className="n">Events</th></tr></thead><tbody>{Object.entries(r.rule_counts).map(([k, v]) => <tr key={k}><td>{RULES[k]}{k === r.primary_rule ? ' (in use)' : ''}</td><td className="n">{v.events}</td></tr>)}</tbody></table>
      </section>
    </div>
    <section className="panel"><h2>Data freshness</h2>
      <div className="scroll"><table><thead><tr><th>Feed</th><th>Source</th><th>Observed</th><th>Retrieved</th><th>Age of last value</th><th>Licence</th></tr></thead><tbody>
        <FeedRow f={run.feeds.meter} name="Meter" tz={tz} /><FeedRow f={run.feeds.weather} name="Weather" tz={tz} />
        <tr><th scope="row">Compared</th><td>Both feeds, {r.interval_minutes}-minute intervals</td><td>{day(run.start)}<br />to {day(run.end)}</td><td colSpan={3}>{tz}</td></tr></tbody></table></div>
      <div className="row"><button onClick={() => live.mutate()} disabled={live.isPending}>{live.isPending ? 'Checking' : 'Check live weather'}</button><span className="note">Separate from this assessment. Nothing here changes its results.</span></div>
      <div role="status">{live.isError && <p className="err">{live.error.message}</p>}
        {live.data && <>{live.data.error && <p className="banner warn">{live.data.error.message} {live.data.data ? 'Showing the last successful snapshot.' : 'There is no earlier snapshot to show.'}</p>}
          {live.data.data && <p>Latest hour ends {when(live.data.data.observed_end, tz)} plant time: {num(live.data.data.latest_ghi)} W/m², peak {num(live.data.data.peak_ghi)} W/m² over {live.data.data.hours} hours. {live.data.data.evidence_type}, retrieved {when(live.data.data.retrieved_at, tz)}. <a href={live.data.data.attribution_url} target="_blank" rel="noreferrer">{live.data.data.attribution}</a></p>}</>}</div>
    </section>
    <div className="two even">
      <section className="panel"><h2>Assess other dates</h2><form className="row" onSubmit={(e) => { e.preventDefault(); start.mutate() }}>
        <label>First day<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} required /></label><label>Last day<input type="date" value={to} onChange={(e) => setTo(e.target.value)} required /></label>
        <button className="primary" disabled={start.isPending}>Run assessment</button></form>
        {start.isError && <p className="err" role="alert">{start.error.message}</p>}
        <p className="note">Both feeds cover {when(run.feeds.meter.observed_start, tz, false)} to {when(run.feeds.meter.observed_end, tz, false)} where they overlap.</p></section>
      <section className="panel"><h2>Site</h2><p>{plant.latitude}, {plant.longitude} ({tz})</p>
        <p>{run.plant.dc_kwp} kWp DC, {run.plant.ac_limit_kw} kW AC limit, tilt {run.plant.tilt}°, azimuth {run.plant.azimuth}°</p>
        <p className="note"><a href={`https://www.openstreetmap.org/?mlat=${plant.latitude}&mlon=${plant.longitude}#map=16/${plant.latitude}/${plant.longitude}`} target="_blank" rel="noreferrer">Open the location on a map</a> (needs internet)</p></section>
    </div>
  </>
}
