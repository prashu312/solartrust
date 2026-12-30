const fmts = new Map<string, Intl.DateTimeFormat>()
function parts(ms: number, tz: string) {
  let f = fmts.get(tz)
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' })
    fmts.set(tz, f)
  }
  const o: Record<string, number> = {}
  for (const p of f.formatToParts(ms)) if (p.type !== 'literal') o[p.type] = Number(p.value)
  return Date.UTC(o.year, o.month - 1, o.day, o.hour, o.minute, o.second)
}
/** UTC epoch -> an epoch whose UTC fields read as plant local time. */
export const toWall = (ms: number, tz: string) => parts(ms, tz)
/** Plant wall time "YYYY-MM-DDTHH:mm" -> UTC epoch. */
export function fromWall(s: string, tz: string): number {
  const want = Date.parse(s + ':00Z')
  let t = want - (parts(want, tz) - want)
  t += want - parts(t, tz)
  return t
}
export const wallString = (ms: number, tz: string) => new Date(toWall(ms, tz)).toISOString().slice(0, 16)
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export function when(x: string | number, tz: string, time = true) {
  const d = new Date(toWall(typeof x === 'number' ? x : Date.parse(x), tz))
  const day = `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`
  return time ? `${day}, ${d.toISOString().slice(11, 16)}` : day
}
export const day = (s: string) => `${Number(s.slice(8, 10))} ${MON[Number(s.slice(5, 7)) - 1]} ${s.slice(0, 4)}`
export const num = (x: number | null | undefined, d = 0) => x == null ? 'Unavailable' : x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
export const signed = (x: number, d = 0) => (x > 0 ? '+' : x < 0 ? '\u2212' : '') + num(Math.abs(x), d)
export const money = (x: number | null | undefined, cur: string) => x == null ? 'Unavailable'
  : new Intl.NumberFormat('en-US', { style: 'currency', currency: cur || 'INR', currencyDisplay: 'narrowSymbol' }).format(x)
export function age(sec: number) {
  if (sec < 5400) return `${Math.max(1, Math.round(sec / 60))} min`
  if (sec < 172800) return `${Math.round(sec / 3600)} h`
  if (sec < 86400 * 730) return `${Math.round(sec / 86400)} days`
  return `${(sec / 86400 / 365.25).toFixed(1)} years`
}
export const words = (s: string) => { const t = s.replaceAll('_', ' '); return t[0].toUpperCase() + t.slice(1) }
export const RULES: Record<string, string> = { ml_band: 'Below learned 90% bound', physics_band: 'Below physics 90% bound', fixed_pct: '20% below physics' }
