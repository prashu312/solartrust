import { type KeyboardEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import type { History } from './api'
import { day, num } from './util'

export type Layer = 'measured' | 'physics' | 'sunlight'
// One lightness-ordered ramp: night, ember, sun.
const STOPS: [number, [number, number, number]][] = [[0, [13, 24, 46]], [0.04, [30, 34, 62]], [0.3, [122, 50, 40]], [0.62, [226, 112, 27]], [0.85, [255, 182, 39]], [1, [255, 243, 196]]]
const LUT = Array.from({ length: 251 }, (_, i) => {
  const x = i / 250, k = Math.max(1, STOPS.findIndex(([s]) => s >= x)), [a, ca] = STOPS[k - 1], [b, cb] = STOPS[k]
  return ca.map((v, j) => Math.round(v + (cb[j] - v) * (x - a) / (b - a)))
})
export const RAMP = `linear-gradient(90deg, ${STOPS.map(([s, c]) => `rgb(${c.join(' ')}) ${s * 100}%`).join(', ')})`

/** Every interval of the whole record: one column per day, one row per time of day. */
export function Carpet({ h, layer, height, onPick, picked, caption }: { h: History; layer: Layer; height: number; onPick?: (dayIndex: number) => void; picked?: number | null; caption?: string }) {
  const cv = useRef<HTMLCanvasElement>(null)
  const bytes = useMemo(() => Uint8Array.from(atob(h.grid[layer]), (c) => c.charCodeAt(0)), [h, layer])
  const [at, setAt] = useState<{ d: number; s: number } | null>(null)
  const n = h.days.length, top = layer === 'sunlight' ? h.sunlight_top : h.ac_limit_kw, unit = layer === 'sunlight' ? 'W/m²' : 'kW'
  useEffect(() => {
    const c = cv.current!, x = c.getContext('2d')!
    c.width = n; c.height = h.slots
    const im = x.createImageData(n, h.slots)
    for (let d = 0; d < n; d++) for (let s = 0; s < h.slots; s++) {
      const v = bytes[d * h.slots + s], o = ((h.slots - 1 - s) * n + d) * 4, p = v === 255 ? [92, 102, 120] : LUT[v]
      im.data[o] = p[0]; im.data[o + 1] = p[1]; im.data[o + 2] = p[2]; im.data[o + 3] = 255
    }
    x.putImageData(im, 0, 0)
  }, [bytes, n, h.slots])
  const locate = (e: PointerEvent) => {
    const r = cv.current!.getBoundingClientRect()
    return { d: Math.min(n - 1, Math.max(0, Math.floor((e.clientX - r.left) / r.width * n))), s: Math.min(h.slots - 1, Math.max(0, h.slots - 1 - Math.floor((e.clientY - r.top) / r.height * h.slots))) }
  }
  const keys = (e: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowLeft: -1, PageDown: 30, PageUp: -30 }[e.key]
    if (step) { e.preventDefault(); setAt((p) => ({ d: Math.min(n - 1, Math.max(0, (p?.d ?? picked ?? 0) + step)), s: p?.s ?? Math.floor(h.slots / 2) })) }
    if ((e.key === 'Enter' || e.key === ' ') && at) { e.preventDefault(); onPick?.(at.d) }
  }
  const years = h.days.map((d, i) => [d, i] as const).filter(([d], i) => n > 400 ? d.endsWith('-01-01') : i % Math.ceil(n / 7) === 0)
  const v = at ? bytes[at.d * h.slots + at.s] : 0
  const min = at ? at.s * h.minutes : 0
  return <figure className="carpet">
    <div className="carpet-plot" style={{ height }}>
      <div className="hours" aria-hidden="true"><span>24:00</span><span>18:00</span><span>12:00</span><span>06:00</span><span>00:00</span></div>
      <div className="carpet-box">
        <canvas ref={cv} role="img" tabIndex={0} aria-label={`${layer} for every ${h.minutes} minutes from ${day(h.days[0])} to ${day(h.days[n - 1])}. Use the arrow keys to move by day${onPick ? ' and Enter to choose one' : ''}.`}
          onPointerMove={(e) => setAt(locate(e))} onPointerLeave={() => setAt(null)} onKeyDown={keys} onClick={(e) => onPick?.(locate(e as unknown as PointerEvent).d)} style={{ cursor: onPick ? 'pointer' : 'crosshair' }} />
        {h.labels.map((l) => { const a = h.days.indexOf(l.start), b = h.days.indexOf(l.end); return a < 0 ? null : <span key={l.start} className="mark" style={{ left: `${a / n * 100}%`, width: `${(b - a + 1) / n * 100}%` }} /> })}
        {picked != null && <span className="cursor" style={{ left: `${(picked + 0.5) / n * 100}%` }} />}
        {at && <div className="tip" style={at.d > n / 2 ? { right: `${(1 - at.d / n) * 100 + 1}%` } : { left: `${at.d / n * 100 + 1}%` }}><b>{day(h.days[at.d])}, {String(Math.floor(min / 60)).padStart(2, '0')}:{String(min % 60).padStart(2, '0')}</b><br />{v === 255 ? 'No reading' : `${num(v / 250 * top)} ${unit}`}</div>}
      </div>
    </div>
    <div className="years" aria-hidden="true">{years.map(([d, i]) => <span key={d} style={{ left: `${i / n * 100}%` }}>{n > 400 ? d.slice(0, 4) : day(d).slice(0, -5)}</span>)}</div>
    <figcaption><span>{caption}</span><span className="ramp">0<i style={{ background: RAMP }} />{num(top)} {unit}</span></figcaption>
  </figure>
}
