import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type EventLog, type LoggedEvent, type Plant } from './api'
import type { Go } from './legacy'
import { num, wallString, when, words } from './util'

const move = (d: string, n: number) => new Date(Date.parse(d + 'T00:00Z') + n * 864e5).toISOString().slice(0, 10)
export function Labels({ plant, go }: { plant: Plant; go: Go }) {
  const qc = useQueryClient(), key = ['log', plant.id, plant.version], [only, setOnly] = useState(false)
  const q = useQuery({ queryKey: key, queryFn: () => api<EventLog>(`/plants/${plant.id}/event-log`) })
  const save = useMutation({ mutationFn: (b: object) => api<EventLog>(`/plants/${plant.id}/event-log`, { method: 'PUT', body: b }), onSuccess: (d) => qc.setQueryData(key, d) })
  const look = useMutation({ mutationFn: (e: LoggedEvent) => { const a = move(wallString(Date.parse(e.start), plant.timezone).slice(0, 10), -3), b = move(wallString(Date.parse(e.end), plant.timezone).slice(0, 10), 3), z = move(q.data!.period[1], -1)
    return api<{ run_id: string }>('/runs', { body: { plant_id: plant.id, start: a < q.data!.period[0] ? q.data!.period[0] : a, end: b > z ? z : b, mode: plant.demo ? 'replay' : 'connected' } }) }, onSuccess: (r) => go('evidence', r.run_id) })
  const d = q.data
  if (!d) return <div className="loading" role="status">{q.isError ? <p className="err" role="alert">{q.error.message}</p> : 'Finding events'}</div>
  return <><div className="page-title"><h1>Event labels</h1><p>An alert only counts as a false alarm once someone has checked what happened. Compare each event with inverter logs or maintenance records and record what you find.</p></div>
    <section className="panel"><p className="lead">{d.labelled} of {d.events.length} events labelled. {d.false_alarm_share_pct == null ? 'No false-alarm share yet.' : `${num(d.false_alarm_share_pct)}% of labelled events were false alarms (95% interval ${num(d.false_alarm_ci![0])} to ${num(d.false_alarm_ci![1])}%).`}</p>
      <progress max={d.events.length} value={d.labelled} aria-label="Events labelled" /><p className="note">{d.labelled < 20 ? 'With so few labels this share says very little. ' : ''}Labels are saved on this laptop and survive a demo reset.</p>
      <label className="check"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Show unlabelled only</label>{(save.isError || look.isError) && <p className="err" role="alert">{(save.error ?? look.error)?.message}</p>}</section>
    <section className="panel events">{d.events.filter((e) => !only || !e.label).map((e) => <Row key={e.start} e={e} d={d} save={(label, note) => save.mutate({ start: e.start, end: e.end, label, note })} look={() => look.mutate(e)} />)}</section></>
}

function Row({ e, d, save, look }: { e: LoggedEvent; d: EventLog; save: (label: string | null, note: string) => void; look: () => void }) {
  const [note, setNote] = useState(e.source === 'you' ? e.note : '')
  return <article className={e.label ? 'done' : ''}><div><h3>{when(e.start, d.timezone)} to {when(e.end, d.timezone)}</h3><p>{words(e.flag)}, {num(e.gap_kwh)} kWh gap, sunlight averaged {num(e.mean_ghi)} W/m²</p>{e.source === 'inverter evidence' && <p className="note">Pre-labelled from inverter evidence. {e.note}</p>}<button className="link" onClick={look}>Inspect this event</button></div>
    <label>What happened<select value={e.label ?? ''} onChange={(x) => save(x.target.value || null, note)}><option value="">Not checked yet</option>{Object.entries(d.choices).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    <label>Evidence or note<input value={note} maxLength={500} onChange={(x) => setNote(x.target.value)} onBlur={() => { if (e.label && note !== (e.source === 'you' ? e.note : '')) save(e.label, note) }} placeholder="Log entry, date checked" /></label></article>
}
