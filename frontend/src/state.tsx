import { useQuery } from '@tanstack/react-query'
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, type Plant } from './api'

export type Source = 'ground' | 'nasa' | 'nsrdb'
export const SOURCES: Source[] = ['ground', 'nasa', 'nsrdb']
export const SRC: Record<Source, string> = { ground: 'Ground sensors', nasa: 'NASA POWER', nsrdb: 'NSRDB' }
interface App { plants: Plant[]; plant: Plant | undefined; setPlant: (id: number) => void; source: Source; setSource: (s: Source) => void; start: string; end: string; setRange: (a: string, b: string) => void; open: (n: Partial<View>, to?: string) => void; notice: string; clearNotice: () => void; error: Error | null; retry: () => void }
const Ctx = createContext<App | null>(null)
const KEY = 'solartrust-view'
const saved = (): Partial<{ plant: number; source: Source; start: string; end: string }> => { try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') } catch { return {} } }

const FIRST = '2019-01-01', LAST = '2023-10-31'
const day = (x: string | null) => !!x && /^\d{4}-\d\d-\d\d$/.test(x) && !Number.isNaN(Date.parse(x)) && new Date(`${x}T00:00Z`).toISOString().slice(0, 10) === x
const code = (p: Plant) => p.slug.match(/^pvdaq-(\d+)$/)?.[1] ?? String(p.id)
interface View { plant: number; source: Source; start: string; end: string }

/**
 * Plant, data source and dates live in the address, so a refresh, the back button and a copied link all show the same thing.
 * Order: a valid value in the address, then the last choice on this computer, then the default.
 */
export function AppState({ children }: { children: ReactNode }) {
  const loc = useLocation(), nav = useNavigate(), q = useQuery({ queryKey: ['plants'], queryFn: () => api<Plant[]>('/plants') })
  const [mem, setMem] = useState<View>(() => { const s = saved(); return { plant: s.plant ?? 0, source: SOURCES.includes(s.source as Source) ? s.source! : 'nsrdb', start: day(s.start ?? null) ? s.start! : '2022-01-01', end: day(s.end ?? null) ? s.end! : '2022-12-31' } })
  const [notice, setNotice] = useState('')
  const u = useMemo(() => new URLSearchParams(loc.search), [loc.search]), plants = useMemo(() => q.data ?? [], [q.data]), live = plants.filter((p) => !p.archived)
  const wantP = u.get('plant'), wantS = u.get('source') as Source | null, a = u.get('start'), b = u.get('end')
  const asked = wantP ? live.find((p) => code(p) === wantP) ?? live.find((p) => String(p.id) === wantP) : undefined
  const plant = asked ?? live.find((p) => p.id === mem.plant) ?? live[0]
  const okDates = day(a) && day(b) && a! <= b! && (!plant?.hourly || (a! <= LAST && b! >= FIRST))
  const source = wantS && SOURCES.includes(wantS) ? wantS : mem.source, start = okDates ? a! : mem.start, end = okDates ? b! : mem.end
  const shared = (v: View, p: Plant | undefined, keep?: URLSearchParams) => { const x = new URLSearchParams(keep); if (p) x.set('plant', code(p)); else if (v.plant) x.set('plant', String(v.plant)); x.set('source', v.source); x.set('start', v.start); x.set('end', v.end); return x }
  // Complete or correct the address without adding a step to the history
  useEffect(() => {
    // Back or a click may already have changed the real address while the old page is still on screen. Writing now would undo that step.
    if (window.location.pathname !== loc.pathname || window.location.search !== loc.search) return
    if (!plant || loc.pathname === '/' || (wantP && !asked && q.isFetching)) return
    const wrong = [wantP && !asked ? `plant ${wantP} is not available (it may be archived or deleted)` : '', (a || b) && !okDates && !(day(a) && !b) ? 'the dates are not valid for this plant' : '', wantS && !SOURCES.includes(wantS) ? `data source ${wantS} is unknown` : ''].filter(Boolean)
    if (wrong.length) setNotice(`This link could not be followed exactly: ${wrong.join('; ')}. The last valid choice is shown.`)
    const next = shared({ plant: plant.id, source, start, end }, plant, u).toString()
    if (next !== u.toString()) void nav({ pathname: loc.pathname, search: next, hash: loc.hash }, { replace: true })
    const now = { plant: plant.id, source, start, end }
    setMem((m) => m.plant === now.plant && m.source === now.source && m.start === now.start && m.end === now.end ? m : now)
    try { localStorage.setItem(KEY, JSON.stringify(now)) } catch { /* private window */ }
    // `shared` only reads its arguments
     
  }, [plant, loc.pathname, loc.search, loc.hash, wantP, asked, q.isFetching, a, b, okDates, wantS, source, start, end, u, nav])
  const put = (n: Partial<View>, to = loc.pathname) => {
    setNotice('')
    const v = { plant: plant?.id ?? 0, source, start, end, ...n }, p = live.find((x) => x.id === v.plant)
    // Another plant drops what belonged to the old one, such as an open incident or run
    const [path, own] = to.split('?')
    const keep = own !== undefined ? new URLSearchParams(own) : to !== loc.pathname || (n.plant !== undefined && n.plant !== plant?.id) ? undefined : u
    void nav({ pathname: path, search: shared(v, p, keep).toString() })
  }
  const app: App = { plants, plant, setPlant: (id) => put({ plant: id }), source, setSource: (s) => put({ source: s }), start, end, setRange: (x, y) => put({ start: x, end: y }), open: put, notice, clearNotice: () => setNotice(''), error: q.error, retry: () => void q.refetch() }
  return <Ctx value={app}>{children}</Ctx>
}
export function useApp() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useApp needs AppState')
  return c
}
