import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Plant, type Run } from './api'
import { Evidence } from './Evidence'
import { Overview } from './Overview'
import { Scenario } from './Scenario'
import { useApp } from './state'
import { day } from './util'

/** Half-hour assessments: the original evidence workflow, kept as its own area. */
export type Page = 'overview' | 'evidence' | 'scenario' | 'history' | 'experiments' | 'labels' | 'model' | 'import' | 'library' | 'home'
export type Go = (p: Page, run?: string) => void
export const PATHS: Record<Page, string> = { overview: '/assessment/overview', evidence: '/assessment/evidence', scenario: '/assessment/scenario', history: '/research-lab/history', experiments: '/research-lab/half-hour', labels: '/fault-detection/labels', model: '/research-lab/published', import: '/integrations/import', library: '/research-lab/data', home: '/story' }
const DONE = new Set(['succeeded', 'failed'])

export function useRun(id: string | null) {
  return useQuery({ queryKey: ['run', id], enabled: !!id, queryFn: () => api<Run>(`/runs/${id}`), refetchInterval: (q) => q.state.data && !DONE.has(q.state.data.status) ? 400 : false })
}
export function useGo(): Go {
  const nav = useNavigate()
  return (p, run) => { void nav(PATHS[p] + (run ? `?run=${run}` : '')) }
}

export function useCurrentRun() {
  const { plant } = useApp(), [q] = useSearchParams()
  return useRun(q.get('run') ?? plant?.runs[0]?.id ?? null)
}

export function Assessment() {
  const { plant, plants } = useApp(), nav = useNavigate(), loc = useLocation(), [q, setQ] = useSearchParams(), qc = useQueryClient()
  const view = loc.pathname.split('/')[2] ?? 'overview', id = q.get('run') ?? plant?.runs[0]?.id ?? null
  const run = useRun(id), [at, setAt] = useState<number | null>(null), [note, setNote] = useState('')
  const own = plants.find((p) => p.id === run.data?.plant_id) ?? plant
  const open = (r: string, p: string = 'overview') => { setAt(null); setNote(''); void nav(`/assessment/${p}?run=${r}`) }
  const retry = useMutation({ mutationFn: () => api(`/runs/${id}/retry`, { method: 'POST' }), onSuccess: () => qc.invalidateQueries({ queryKey: ['run', id] }) })
  const reset = useMutation({ mutationFn: () => api<{ runs_deleted: number; scenarios_deleted: number }>('/demo/reset', { method: 'POST' }), onSuccess: (r) => { setAt(null); setQ({}); setNote(`Demo reset. Removed ${r.scenarios_deleted} scenarios and ${r.runs_deleted} derived runs. Original totals are shown.`); void qc.invalidateQueries() }, onError: (e) => setNote(e.message) })
  const r = run.data, runs = own?.runs ?? []
  return <>
    <div className="page-title"><h1>Half-hour assessment</h1><p>The detailed evidence view: one period, meter against NSRDB at 30 minutes, with every calculation step.</p></div>
    <div className="toolbar"><nav className="tabs" aria-label="Assessment views">{['overview', 'evidence', 'scenario'].map((v) => <Link key={v} to={`/assessment/${v}${q.get('run') ? `?run=${q.get('run')}` : ''}`} aria-current={v === view ? 'page' : undefined}>{v[0].toUpperCase() + v.slice(1)}</Link>)}</nav>
      <label>Assessment<select value={runs.some((x) => x.id === id) ? id! : ''} onChange={(e) => open(e.target.value, view)} disabled={!runs.length}>{!runs.some((x) => x.id === id) && <option value="">{runs.length ? (r?.mode === 'scenario' ? 'Scenario open' : 'Repriced run open') : 'None yet'}</option>}{runs.map((x) => <option key={x.id} value={x.id}>{day(x.start)} to {day(x.end)}: {x.events} {x.events === 1 ? 'event' : 'events'}</option>)}</select></label>
      <button onClick={() => reset.mutate()} disabled={reset.isPending}>Reset demo</button></div>
    {note && <p className="banner info" role="status">{note}</p>}
    {r?.simulated && <p className="banner" role="note">{r.mode === 'scenario' ? `Simulated: "${r.scenario?.name}". The meter series was altered on purpose; the original data is unchanged.` : 'Synthetic fixture. Both feeds are computer generated, not observations.'}</p>}
    {run.isError ? <div className="panel" role="alert"><p className="err">{run.error.message}</p><button onClick={() => setQ({})}>Open the default assessment</button></div>
      : !id ? <div className="panel empty"><h2>No assessment yet for {plant?.name}</h2><p>Add weather and meter readings for the same dates, then run an assessment.</p><Link className="btn primary" to="/integrations/import">Import and connect</Link></div>
      : !r || !own ? <div className="loading" role="status">Loading assessment</div>
      : r.status === 'failed' ? <div className="panel" role="alert"><h2>The assessment did not finish</h2><p>{r.error?.message}</p><button className="primary" onClick={() => retry.mutate()}>Retry</button></div>
      : r.status !== 'succeeded' ? <div className="loading" role="status"><span>{r.stage}</span><progress max={100} value={r.progress} /></div>
      : view === 'evidence' ? <Evidence key={r.id} run={r} at={at} setAt={setAt} /> : view === 'scenario' ? <Scenario key={r.scenario?.base_run_id ?? r.id} run={r} open={open} />
      : <Overview run={r} plant={own as Plant} open={open} inspect={(ms) => { setAt(ms); void nav(`/assessment/evidence${q.get('run') ? `?run=${q.get('run')}` : ''}`) }} />}
  </>
}
