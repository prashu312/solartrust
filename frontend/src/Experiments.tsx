import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api, type Experiment, type ModelRow, type Plant, type RuleRow } from './api'
import { axis, base, Chart } from './Chart'
import { useColors } from './theme'
import { num, RULES, signed, when } from './util'

const NAMES: Record<string, string> = { fixed_pct: 'Fixed percentage', physics_band: 'Calibrated physics range', ml_band: 'Calibrated learned range' }
const list = (s: string) => s.split(/[ ,]+/).filter(Boolean).map(Number)
const PRESETS = [
  { q: 'How long must a dip last before it is worth an alert?', kind: 'rules', runs: '2, 3, 4, 6, 8', losses: '20, 30, 50', level: '90' },
  { q: 'How small a loss can each rule catch?', kind: 'rules', runs: '3', losses: '10, 20, 30, 40, 50, 75', level: '90' },
  { q: 'Does a tighter 80% range find more without flooding you?', kind: 'rules', runs: '3, 6', losses: '20, 30, 50', level: '80' },
  { q: 'Which algorithm corrects the physics best?', kind: 'models', algos: ['boosted trees', 'random forest', 'linear'], groups: [], months: [] },
  { q: 'Which inputs actually matter?', kind: 'models', algos: ['boosted trees'], groups: ['irradiance', 'weather', 'sun position', 'calendar', 'physics estimate'], months: [] },
  { q: 'How much history does a new plant need?', kind: 'models', algos: ['boosted trees'], groups: [], months: [3, 6, 12, 18] },
] as const

export function Experiments({ plant }: { plant: Plant }) {
  const qc = useQueryClient()
  const [kind, setKind] = useState<'rules' | 'models'>('rules'), [name, setName] = useState<string>(PRESETS[0].q), [period, setPeriod] = useState<'explore' | 'confirm'>('explore')
  const [runs, setRuns] = useState<string>(PRESETS[0].runs), [losses, setLosses] = useState<string>(PRESETS[0].losses), [level, setLevel] = useState('90'), [fixed, setFixed] = useState('20'), [seed, setSeed] = useState('20240611')
  const [algos, setAlgos] = useState<string[]>(['boosted trees', 'random forest', 'linear']), [groups, setGroups] = useState<string[]>([]), [months, setMonths] = useState<number[]>([])
  const [open, setOpen] = useState<string | null>(null)
  const all = useQuery({ queryKey: ['experiments', plant.id], queryFn: () => api<Experiment[]>(`/experiments?plant_id=${plant.id}`) })
  const id = open ?? all.data?.find((e) => e.status === 'succeeded')?.id ?? null
  const one = useQuery({ queryKey: ['experiment', id], enabled: !!id, queryFn: () => api<Experiment>(`/experiments/${id}`), refetchInterval: (q) => q.state.data && ['queued', 'running'].includes(q.state.data.status) ? 500 : false })
  const start = useMutation({ mutationFn: () => api<{ experiment_id: string; deduplicated: boolean }>('/experiments', { body: { plant_id: plant.id, kind, name,
    ...(kind === 'rules' ? { rules: { period, min_runs: list(runs), losses: list(losses), level: Number(level) / 100, fixed_pct: Number(fixed), seed: Number(seed) } } : { models: { period, algorithms: algos, remove_groups: groups, training_months: months, seed: Number(seed) } }) } }),
    onSuccess: (r) => { setOpen(r.experiment_id); void qc.invalidateQueries({ queryKey: ['experiments', plant.id] }) } })
  const del = useMutation({ mutationFn: (x: string) => api(`/experiments/${x}`, { method: 'DELETE' }), onSuccess: () => { setOpen(null); void qc.invalidateQueries({ queryKey: ['experiments', plant.id] }) } })
  const load = (p: (typeof PRESETS)[number]) => { setName(p.q); setKind(p.kind); if (p.kind === 'rules') { setRuns(p.runs); setLosses(p.losses); setLevel(p.level) } else { setAlgos([...p.algos]); setGroups([...p.groups]); setMonths([...p.months]) } }
  const flip = <T,>(x: T[], v: T) => x.includes(v) ? x.filter((y) => y !== v) : [...x, v]
  const checks = <T extends string | number>(legend: string, opts: readonly T[], v: T[], set: (x: T[]) => void, f: (x: T) => string = String) => <fieldset className="checks"><legend>{legend}</legend>{opts.map((o) => <label className="check" key={o}><input type="checkbox" checked={v.includes(o)} onChange={() => set(flip(v, o))} /> {f(o)}</label>)}</fieldset>
  const e = one.data
  return <>
    <div className="page-title"><h1>Experiment lab</h1><p>Pick a question or design your own. Every run stores its settings, data checksums, code version and random seed, so anyone can repeat it.</p></div>
    <div className="questions">{PRESETS.map((p) => <button key={p.q} aria-pressed={name === p.q} onClick={() => load(p)}>{p.q}</button>)}</div>
    <div className="lab">
      <form className="panel" onSubmit={(x) => { x.preventDefault(); start.mutate() }}><h2>Design</h2>
        <label>Question<input value={name} maxLength={120} onChange={(x) => setName(x.target.value)} required minLength={2} /></label>
        <label>Study<select value={kind} onChange={(x) => setKind(x.target.value as 'rules')}><option value="rules">Alert rules: missed losses against alerts</option><option value="models">Models: accuracy of the estimate</option></select></label>
        {kind === 'rules' ? <><label>Low intervals in a row<input value={runs} onChange={(x) => setRuns(x.target.value)} required /></label><label>Injected losses, %<input value={losses} onChange={(x) => setLosses(x.target.value)} required /></label>
          <div className="pair"><label>Range level, %<input type="number" min={60} max={98} value={level} onChange={(x) => setLevel(x.target.value)} required /></label><label>Fixed rule, %<input type="number" min={5} max={80} value={fixed} onChange={(x) => setFixed(x.target.value)} required /></label></div></>
          : <>{checks('Algorithms', ['boosted trees', 'random forest', 'linear'], algos, setAlgos)}{checks('Also try boosted trees without', ['irradiance', 'weather', 'sun position', 'calendar', 'physics estimate'], groups, setGroups)}{checks('Also try less history', [3, 6, 12, 18], months, setMonths, (m) => `${m} months`)}</>}
        <label>Random seed<input type="number" min={0} value={seed} onChange={(x) => setSeed(x.target.value)} required /></label>
        <fieldset className="checks"><legend>Data to judge on</legend><label className="check"><input type="radio" name="period" checked={period === 'explore'} onChange={() => setPeriod('explore')} /> Explore: calibration period</label><label className="check"><input type="radio" name="period" checked={period === 'confirm'} onChange={() => setPeriod('confirm')} /> Confirm: test period</label></fieldset>
        <p className="note">{period === 'explore' ? 'Try ideas here freely. The ranges were calibrated on this period, so alert counts look slightly better than they should.' : 'Use this once, after you have settled on a design. Every look at the test period weakens it as proof.'}</p>
        <button className="primary" disabled={start.isPending || (kind === 'models' && !algos.length)}>{start.isPending ? 'Starting' : 'Run experiment'}</button>{start.isError && <p className="err" role="alert">{start.error.message}</p>}</form>
      <div className="stack">{!id ? <section className="panel empty"><h2>No results yet</h2><p>{all.isError ? all.error.message : 'Choose a question above and run it. Most finish within half a minute.'}</p></section> : !e ? <div className="loading">Loading experiment</div>
        : e.status === 'failed' ? <section className="panel" role="alert"><h2>{e.name}</h2><p className="err">{e.error?.message}</p></section>
        : e.status !== 'succeeded' ? <section className="panel" role="status"><h2>{e.name}</h2><p>{e.stage}</p><progress max={100} value={e.progress} /></section>
        : <><section className="panel"><div className="head"><h2>{e.name}</h2><span className={`badge ${e.params.period === 'confirm' ? 'connected' : 'replay'}`}>{e.params.period === 'confirm' ? 'Confirm' : 'Explore'}</span></div>{e.kind === 'rules' ? <Rules e={e} /> : <Models e={e} />}</section><Recipe e={e} plant={plant} remove={() => del.mutate(e.id)} /></>}
        {!!all.data?.length && <section className="panel"><h2>Saved experiments</h2><div className="scroll"><table><thead><tr><th>Question</th><th>Data</th><th>Run</th><th>Status</th></tr></thead><tbody>{all.data.map((x) => <tr key={x.id} className={x.id === id ? 'key' : ''}><td><button className="link" onClick={() => setOpen(x.id)}>{x.name}</button></td><td>{x.params.period === 'confirm' ? 'Test' : 'Calibration'}</td><td>{when(x.created_at, Intl.DateTimeFormat().resolvedOptions().timeZone)}</td><td>{x.id === id && e ? e.status : x.status}</td></tr>)}</tbody></table></div></section>}</div>
    </div>
  </>
}

function Rules({ e }: { e: Experiment }) {
  const c = useColors(), rows = e.result!.rows as RuleRow[], ls = [...new Set(rows.map((r) => r.loss_pct))], [pick, setLoss] = useState<number | null>(null)
  const loss = pick != null && ls.includes(pick) ? pick : ls.includes(30) ? 30 : ls[0]
  const sel = useMemo(() => rows.filter((r) => r.loss_pct === loss), [rows, loss])
  const option = useMemo(() => {
    const look: Record<string, [string, string]> = { fixed_pct: [c.sun, 'triangle'], physics_band: [c.physics, 'rect'], ml_band: [c.ml, 'circle'] }
    return { ...base(c), grid: { left: 60, right: 40, top: 62, bottom: 50 }, tooltip: { ...base(c).tooltip, trigger: 'item', formatter: (p: { seriesName: string; data: { r: RuleRow } }) => `<b>${p.seriesName}</b><br>${p.data.r.min_run} in a row<br>${num(p.data.r.alert_days_per_100, 1)} alert days per 100<br>${num(p.data.r.detected_pct, 1)}% caught (95% interval ${num(p.data.r.detected_ci[0])} to ${num(p.data.r.detected_ci[1])}%)` },
      xAxis: { type: 'value', min: 0, ...axis(c, 'Alert days per 100 (fewer is better)'), nameLocation: 'middle', nameGap: 30 }, yAxis: { type: 'value', min: Math.max(0, Math.floor(Math.min(...sel.map((r) => r.detected_pct)) / 10) * 10 - 10), max: 100, ...axis(c, `${loss}% losses caught, %`), nameTextStyle: { color: c.mute, align: 'left', padding: [0, 0, 0, -40] } },
      series: Object.entries(look).filter(([k]) => sel.some((r) => r.rule === k)).map(([k, [color, symbol]]) => ({ type: 'line', name: NAMES[k], symbol, symbolSize: 13, lineStyle: { color, width: 2 }, itemStyle: { color }, label: { show: true, position: 'right', color: c.ink, formatter: (p: { data: { r: RuleRow } }) => String(p.data.r.min_run) }, labelLayout: { hideOverlap: true },
        data: sel.filter((r) => r.rule === k).map((r) => ({ value: [r.alert_days_per_100, r.detected_pct], r })) })), }
  }, [c, sel, loss])
  const ok = sel.filter((r) => r.detected_pct >= 80).sort((a, b) => a.alert_days_per_100 - b.alert_days_per_100)[0]
  return <><p className="lead">{ok ? `To catch at least 80% of ${loss}% losses, the quietest setting here is ${NAMES[ok.rule].toLowerCase()} with ${ok.min_run} intervals in a row: ${num(ok.alert_days_per_100, 1)} alert days per 100.` : `No setting tested caught 80% of ${loss}% losses.`}</p>
    <fieldset className="seg"><legend>Loss size</legend>{ls.map((x) => <label key={x}><input type="radio" name="loss" checked={x === loss} onChange={() => setLoss(x)} /><span>{x}%</span></label>)}</fieldset>
    <Chart option={option} height={380} label={`Alert frequency against share of ${loss} percent losses caught`} /><p className="note">Numbers beside points are low intervals required in a row. Losses were injected into copies of {e.result!.days_tested} normal days. Alerts outside known outages have no confirmed cause.</p>
    <details><summary>All numbers</summary><div className="scroll"><table><thead><tr><th>Rule</th><th className="n">In a row</th><th className="n">Loss</th><th className="n">Caught</th><th className="n">95% interval</th><th className="n">Alert days / 100</th><th className="n">Delay</th></tr></thead><tbody>{rows.map((r) => <tr key={`${r.rule}${r.min_run}-${r.loss_pct}`}><td>{NAMES[r.rule] ?? RULES[r.rule]}</td><td className="n">{r.min_run}</td><td className="n">{r.loss_pct}%</td><td className="n">{num(r.detected_pct, 1)}%</td><td className="n">{num(r.detected_ci[0])} to {num(r.detected_ci[1])}%</td><td className="n">{num(r.alert_days_per_100, 1)}</td><td className="n">{r.median_delay_min == null ? 'none' : `${num(r.median_delay_min)} min`}</td></tr>)}</tbody></table></div></details></>
}

function Models({ e }: { e: Experiment }) {
  const rows = e.result!.rows as ModelRow[], tr = rows.slice(1), lo = Math.min(0, ...tr.map((r) => r.gain_ci[0])), hi = Math.max(0.1, ...tr.map((r) => r.gain_ci[1])), x = (v: number) => (v - lo) / (hi - lo) * 100
  const best = [...tr].sort((a, b) => a.mae_kw - b.mae_kw)[0]
  return <><p className="lead">{best ? `Lowest average error: ${best.model}, ${best.detail}, at ${num(best.mae_kw, 1)} kW. Physics alone is ${num(rows[0].mae_kw, 1)} kW.` : ''}{best && best.gain_ci[0] <= 0 ? ' The difference could be chance.' : ''}</p>
    <div className="scroll"><table className="gain"><thead><tr><th>Model</th><th className="n">Average error</th><th className="n">Bias</th><th>Improvement over physics, with 95% interval</th></tr></thead><tbody>
      <tr><td><b>physics only</b><br /><span className="note">no training</span></td><td className="n">{num(rows[0].mae_kw, 1)} kW</td><td className="n">{signed(rows[0].bias_kw, 1)} kW</td><td>baseline</td></tr>
      {tr.map((r) => <tr key={r.model + r.detail}><td><b>{r.model}</b><br /><span className="note">{r.detail}</span></td><td className="n">{num(r.mae_kw, 1)} kW</td><td className="n">{signed(r.bias_kw, 1)} kW</td><td><div className="whisk" aria-hidden="true"><i className="zero" style={{ left: `${x(0)}%` }} /><i className="bar" style={{ left: `${x(r.gain_ci[0])}%`, width: `${x(r.gain_ci[1]) - x(r.gain_ci[0])}%` }} /><i className="dot" style={{ left: `${x(r.gain_vs_physics_kw)}%` }} /></div>{signed(r.gain_vs_physics_kw, 1)} kW ({signed(r.gain_ci[0], 1)} to {signed(r.gain_ci[1], 1)})</td></tr>)}</tbody></table></div>
    <p className="note">{num(e.result!.test_intervals)} daylight intervals over {e.result!.test_days} days. Intervals come from {e.result!.bootstrap}, because errors within a day are related.</p></>
}

function Recipe({ e, plant, remove }: { e: Experiment; plant: Plant; remove: () => void }) {
  const [ok, setOk] = useState(false)
  const cite = `SolarTrust experiment ${e.id}, "${e.name}", run ${e.created_at.slice(0, 10)}, code ${e.code_version}. Plant: ${plant.name}. ${e.params.period === 'confirm' ? 'Test' : 'Calibration'} period. Meter SHA-256 ${e.inputs?.meter_sha256.slice(0, 12)}, weather SHA-256 ${e.inputs?.weather_sha256.slice(0, 12)}, seed ${String(e.params.seed)}.`
  return <section className="panel"><h2>Repeat or cite this</h2><p className="cite">{cite}</p>{e.confirm_looks != null && <p>This was confirmation run {e.confirm_looks} on this plant&rsquo;s test period. {e.confirm_looks > 1 ? 'Report how many you ran.' : ''}</p>}
    <div className="row"><a className="btn" href={`/api/v1/experiments/${e.id}/results.csv`} download>Download results CSV</a><a className="btn" href={`/api/v1/experiments/${e.id}`} download={`solartrust_experiment_${e.id}.json`}>Download full recipe</a><button onClick={() => void navigator.clipboard.writeText(cite).then(() => setOk(true))}>{ok ? 'Copied' : 'Copy citation'}</button><button onClick={() => { if (confirm('Delete this experiment and its results? This cannot be undone.')) remove() }}>Delete</button></div></section>
}
