import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type Run, type Series } from './api'
import { useRun } from './legacy'
import { GenerationCharts } from './charts'
import { fromWall, num, signed, when, words } from './util'

export function Scenario({ run, open }: { run: Run; open: (id: string, t?: string) => void }) {
  const base = useRun(run.scenario?.base_run_id ?? null)
  const b = run.scenario ? base.data : run
  const tz = run.timezone
  const suggested = run.plant_slug === 'pvdaq-2107' && run.start <= '2022-09-13' && run.end >= '2022-09-13' ? '2022-09-13' : run.start
  const [kind, setKind] = useState('reduction'), [pct, setPct] = useState('30')
  const [d, setD] = useState(suggested), [from, setFrom] = useState('10:00'), [to, setTo] = useState('16:00')
  const mk = useMutation({
    mutationFn: () => {
      const iso = (t: string) => new Date(fromWall(`${d}T${t}`, tz)).toISOString()
      return api<{ run_id: string }>('/scenarios', { body: { run_id: b!.id, name: kind === 'reduction' ? `${pct}% reduction on ${d}` : `${words(kind)} on ${d}`,
        changes: [{ kind, start: iso(from), end: iso(to), ...(kind === 'reduction' ? { percent: Number(pct) } : {}) }] } })
    }, onSuccess: (x) => open(x.run_id, 'scenario'),
  })
  const altered = useQuery({ queryKey: ['ts', run.id], enabled: !!run.scenario, queryFn: () => api<Series>(`/runs/${run.id}/timeseries`) })
  const orig = useQuery({ queryKey: ['ts', b?.id], enabled: !!run.scenario && !!b, queryFn: () => api<Series>(`/runs/${b!.id}/timeseries`) })
  const r = run.result!
  return <>
    <section className="panel"><h2>Try a controlled change</h2><p>Creates a labelled copy of the meter readings, changes it, and runs the same rules with the same trained model. The original readings are never edited.</p>
      <form className="fields" onSubmit={(e) => { e.preventDefault(); mk.mutate() }}>
        <label>Change<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="reduction">Reduce output</option><option value="outage">Complete outage (zero)</option><option value="missing">Missing readings</option></select></label>
        {kind === 'reduction' && <label>Reduction, %<input type="number" min={1} max={100} value={pct} onChange={(e) => setPct(e.target.value)} required /></label>}
        <label>Day<input type="date" value={d} min={run.start} max={run.end} onChange={(e) => setD(e.target.value)} required /></label>
        <label>From<input type="time" step={900} value={from} onChange={(e) => setFrom(e.target.value)} required /></label><label>To<input type="time" step={900} value={to} onChange={(e) => setTo(e.target.value)} required /></label>
        <button className="primary" disabled={mk.isPending || !b}>Create scenario</button></form>
      {mk.isError && <p className="err" role="alert">{mk.error.message}</p>}</section>
    {run.scenario && b?.result && <>
      <section className="panel"><h2>Did the rule react?</h2>
        <p className="lead">{r.events.length > b.result.events.length ? `Yes. ${when(r.events[0].start, tz)} is now flagged, confirmed by ${when(r.events[0].confirmed_at, tz)}.` : r.sensor_gaps.length > b.result.sensor_gaps.length ? 'No low-output event. The missing readings are reported as a sensor gap instead.' : 'No new event. The change stayed inside the model\u2019s 90% range or was too short.'}</p>
        <div className="scroll"><table><thead><tr><th></th><th className="n">Original</th><th className="n">Altered</th></tr></thead><tbody>
          <tr><th scope="row">Measured energy</th><td className="n">{num(b.result.models.physics.measured_kwh)} kWh</td><td className="n">{num(r.models.physics.measured_kwh)} kWh</td></tr>
          {(['physics', 'ml'] as const).map((m) => r.models[m] && b.result!.models[m] && <tr key={m}><th scope="row">Signed gap, {m === 'ml' ? 'learned' : 'physics'}</th><td className="n">{signed(b.result!.models[m]!.signed_gap_kwh)} kWh</td><td className="n">{signed(r.models[m]!.signed_gap_kwh)} kWh</td></tr>)}
          <tr><th scope="row">Review events</th><td className="n">{b.result.events.length}</td><td className="n">{r.events.length}</td></tr>
          <tr><th scope="row">Daylight coverage</th><td className="n">{num(b.result.quality.coverage_pct, 1)}%</td><td className="n">{num(r.quality.coverage_pct, 1)}%</td></tr></tbody></table></div>
        <h3>Recorded changes</h3>{r.scenario_changes?.map((c) => <p key={c.start}>{words(c.kind)}{c.percent && ` ${c.percent}%`}, {when(c.start, tz)} to {when(c.end, tz)}: {c.rows_changed} source rows, {num(c.energy_before_kwh, 1)} kWh became {num(c.energy_after_kwh, 1)} kWh.</p>)}
        <div className="row"><button onClick={() => open(b.id, 'scenario')}>Open the original</button><a className="btn" href={`/api/v1/runs/${run.id}/report.pdf`} download>Download PDF report</a><a className="btn" href={`/api/v1/runs/${run.id}/intervals.csv`} download>Download interval CSV</a></div></section>
      <section className="panel">{altered.data && orig.data ? <GenerationCharts ts={altered.data} original={orig.data} result={r} /> : <div className="loading" role="status">Loading charts</div>}</section></>}
  </>
}
