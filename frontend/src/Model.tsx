import { useQuery } from '@tanstack/react-query'
import { api, type Metrics, type ModelInfo, type Run } from './api'
import { day, num, RULES, signed, words } from './util'

const CASES: Record<string, string> = { reduction_30pct: '30% drop', complete_outage: 'Complete outage' }
export function Model({ run }: { run: Run }) {
  const q = useQuery({ queryKey: ['model', run.id], queryFn: () => api<ModelInfo>(`/runs/${run.id}/model`) })
  if (q.isError) return <div className="panel"><p className="err" role="alert">{q.error.message}</p></div>
  if (!q.data) return <div className="loading" role="status">Loading model evaluation</div>
  const m = q.data, i = m.info
  if (!m.available || !i) return <section className="panel"><h1>No learned model for this assessment</h1><p>{m.reason}</p><p>The physics estimate and the fixed 20% rule still work. No calibrated uncertainty range is available without earlier data.</p></section>
  const e = m.evaluation
  if (!e) return <section className="panel"><h1>Learned model {m.id}</h1><p>This model was fitted to all data before the assessed window, so no separate test period has been scored.</p></section>
  const x = e.excluding_labelled_outage, all = e.all_daylight, alerts = e.observed_alert_frequency_outside_labels
  const rows: [string, (v: Metrics) => string][] = [['Mean absolute error', (v) => `${num(v.mae_kw, 1)} kW`], ['Root mean square error', (v) => `${num(v.rmse_kw, 1)} kW`], ['Bias (estimate minus measured)', (v) => `${signed(v.bias_kw, 1)} kW`],
    ['90% range coverage achieved', (v) => `${num(v.coverage_pct, 1)}%`], ['Mean range width', (v) => `${num(v.mean_band_width_kw, 0)} kW`]]
  const ml = alerts.ml_band.alert_days_per_100, ph = alerts.physics_band.alert_days_per_100, fx = alerts.fixed_pct.alert_days_per_100
  return <>
    <section className="panel"><h1>Does learning from the plant&rsquo;s past help?</h1>
      <p className="lead">{x.ml.mae_kw < x.physics.mae_kw ? `The learned estimate is closer to the meter (${num(x.ml.mae_kw, 1)} against ${num(x.physics.mae_kw, 1)} kW average error). ` : 'The learned estimate is not closer to the meter. '}
        {`It raises alerts on ${num(ml, 1)} days per 100, against ${num(fx, 1)} for a fixed 20% rule`}{ml < ph ? ` and ${num(ph, 1)} for a calibrated physics range.` : `, but a physics estimate with a range calibrated the same way raises fewer still: ${num(ph, 1)}.`}</p>
      <p className="note">Alerts outside the known outage have no confirmed cause, so these are alert frequencies, not false-alarm rates.</p></section>
    <div className="two even">
      <section className="panel"><h2>Accuracy on untouched data</h2><p className="note">{day(e.test_period[0])} up to {day(e.test_period[1])}, {num(x.ml.n)} daylight intervals, known outage left out.</p>
        <div className="scroll"><table><thead><tr><th></th><th className="n">Physics</th><th className="n">Learned</th></tr></thead><tbody>{rows.map(([n, f]) => <tr key={n}><th scope="row">{n}</th><td className="n">{f(x.physics)}</td><td className="n">{f(x.ml)}</td></tr>)}
          <tr><th scope="row">Error with the outage included</th><td className="n">{num(all.physics.mae_kw, 1)} kW</td><td className="n">{num(all.ml.mae_kw, 1)} kW</td></tr></tbody></table></div></section>
      <section className="panel"><h2>Alert rules compared</h2><p className="note">Changes were injected into copies of {e.injection.days_tested} healthy test days, {e.injection.window}.</p>
        <div className="scroll"><table><thead><tr><th>Rule</th><th className="n">Alert days per 100</th>{Object.values(CASES).map((c) => <th className="n" key={c}>{c} flagged</th>)}<th className="n">Delay, 30% drop</th></tr></thead><tbody>
          {Object.keys(RULES).map((r) => <tr key={r}><th scope="row">{RULES[r]}</th><td className="n">{num(alerts[r].alert_days_per_100, 1)}</td>{Object.keys(CASES).map((c) => <td className="n" key={c}>{num(e.injection.cases[c][r].flagged_pct, 1)}%</td>)}<td className="n">{e.injection.cases.reduction_30pct[r].median_delay_min} min</td></tr>)}</tbody></table></div>
        <p>Missing readings raised no low-output alert and were reported as sensor gaps in {num(e.injection.cases.missing_readings.reported_as_sensor_gap_pct ?? 0)}% of tests.</p></section>
    </div>
    <section className="panel"><h2>Known real outage in the test year</h2>{e.labelled_outages.map((o) => <div key={o.start}><p>{day(o.start)} to {day(o.end)}. {o.basis}</p>
      <table><thead><tr><th>Rule</th><th>First confirmed</th></tr></thead><tbody>{Object.keys(RULES).map((r) => <tr key={r}><th scope="row">{RULES[r]}</th><td>{o.rules[r].first_confirmed?.slice(0, 16) ?? 'Not detected'}</td></tr>)}</tbody></table></div>)}</section>
    <div className="two even"><section className="panel"><h2>How it was trained</h2><table><tbody>
      <tr><th scope="row">Training</th><td>{day(i.split.train_start)} up to {day(i.split.train_end)}</td></tr><tr><th scope="row">Calibration</th><td>{day(i.split.train_end)} up to {day(i.split.cal_end)}</td></tr><tr><th scope="row">Test</th><td>{day(i.split.cal_end)} up to {day(i.split.test_end)}</td></tr>
      <tr><th scope="row">Method</th><td>Gradient-boosted trees predict measured minus physics</td></tr><tr><th scope="row">Inputs</th><td>{i.features.join(', ')}</td></tr><tr><th scope="row">Seed</th><td>{i.seed}</td></tr>
      {Object.entries(i.exclusions.train).map(([k, n]) => <tr key={k}><th scope="row">Training rows, {words(k).toLowerCase()}</th><td>{num(n)}</td></tr>)}</tbody></table></section>
      <section className="panel"><h2>Limits</h2><p>The range is calibrated on 2021. A year with different soiling, smoke, shading or inverter behaviour can fall outside it more or less often than 10%.</p><p>Both estimates use the same satellite sunlight, so they share its errors.</p>
        <p>One plant was studied. The result may not carry over to another site.</p><p>Healthy days for the injection test were chosen as complete days within 15% of the learned estimate, which favours the learned rule slightly.</p><p className="note">Model file SHA-256 <code>{m.sha256}</code></p></section></div>
  </>
}
