import { Activity, Bot, Box, BrainCircuit, CalendarClock, CircleDollarSign, Database, FileText, FlaskConical, LayoutDashboard, Map as MapIcon, Menu, Moon, SlidersHorizontal, Sun, SunMedium, TrendingDown, TriangleAlert, Wrench } from 'lucide-react'
import { type ComponentType, lazy, Suspense, useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, setToken } from './api'
import { Connect } from './Connect'
import { Experiments } from './Experiments'
import { Explorer } from './Explorer'
import { Home } from './Home'
import { Labels } from './Labels'
import { Assessment, PATHS, useCurrentRun, useGo } from './legacy'
import { Library } from './Library'
import { Model } from './Model'
import { AppState, SOURCES, SRC, type Source, useApp } from './state'
import { setTheme, useTheme } from './theme'
import { Loading, OpenCase, Range, useApi } from './ui'

const page = (f: () => Promise<Record<string, unknown>>, n: string) => lazy(async () => ({ default: (await f())[n] as ComponentType }))
const p1 = () => import('./pages/overview'), p2 = () => import('./pages/ai'), p3 = () => import('./pages/optimize'), p4 = () => import('./pages/research'), p5 = () => import('./pages/manage')
const Dashboard = page(p1, 'Dashboard'), Plants = page(p1, 'Plants'), Monitoring = page(p1, 'Monitoring'), Geospatial = page(() => import('./pages/geospatial'), 'Geospatial'), Twin = page(() => import('./pages/twin'), 'Twin')
const Forecasting = page(p2, 'Forecasting'), Faults = page(p2, 'Faults'), Explainability = page(p2, 'Explainability'), Financial = page(p3, 'Financial'), Degradation = page(p3, 'Degradation'), Maintenance = page(p3, 'Maintenance'), Simulator = page(p3, 'Simulator')
const Lab = page(p4, 'Lab'), Copilot = page(p5, 'Copilot'), Reports = page(p5, 'Reports'), Integrations = page(p5, 'Integrations'), Demo = page(p5, 'Demo')

const NAV = [
  ['Overview', [['/dashboard', 'Dashboard', LayoutDashboard], ['/plants', 'Plant Management', SunMedium], ['/geospatial', 'Geospatial Intelligence', MapIcon], ['/monitoring', 'Live Monitoring', Activity]]],
  ['AI intelligence', [['/digital-twin', 'Digital Twin', Box], ['/forecasting', 'Energy Forecasting', CalendarClock], ['/fault-detection', 'Fault Detection', TriangleAlert], ['/explainability', 'Explainable AI', BrainCircuit]]],
  ['Optimization', [['/financial', 'Financial Intelligence', CircleDollarSign], ['/degradation', 'Degradation Analysis', TrendingDown], ['/maintenance', 'Predictive Maintenance', Wrench], ['/simulator', 'What-If Simulator', SlidersHorizontal]]],
  ['Research and management', [['/research-lab', 'Research Laboratory', FlaskConical], ['/copilot', 'AI Copilot', Bot], ['/reports', 'Reports', FileText], ['/integrations', 'Data and Integrations', Database]]],
] as const
// Pages on which the shared date range or data source changes what is shown
const DATES = ['/dashboard', '/geospatial', '/fault-detection', '/financial', '/reports'], SOURCE = ['/explainability', '/degradation']

function Shell() {
  const { plants, plant, setPlant, source, setSource, notice, clearNotice, error, retry } = useApp(), theme = useTheme(), loc = useLocation(), [open, setOpen] = useState(false)
  const inc = useApi(plant?.hourly ? `/anomalies?plant_id=${plant.id}&severity=high&status=new&limit=1` : null)
  const path = '/' + loc.pathname.split('/')[1]
  const name = NAV.flatMap(([, x]) => x.map((y) => y)).find(([p]) => p === path)?.[1]
  const [at, setAt] = useState(loc.pathname)
  if (at !== loc.pathname) { setAt(loc.pathname); setOpen(false) }
  useEffect(() => { document.title = name ? `${name} | SolarTrust AI` : 'SolarTrust AI'; scrollTo(0, 0) }, [name, loc.pathname])
  if (error) return <SignIn error={error} retry={retry} />
  if (!plant) return <Loading what="Loading plants" />
  return <div className={`shell ${open ? 'nav-open' : ''}`}>
    <a className="skip" href="#main">Skip to content</a>
    <aside><Link className="brand" to="/dashboard"><svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M4 23h24" stroke="currentColor" strokeWidth="2.5" /><path d="M8 23a8 8 0 0 1 16 0" fill="#ffb627" /><path d="M16 5v5M4.9 11.9l3.5 3.2M27.1 11.9l-3.5 3.2" stroke="#ffb627" strokeWidth="2.5" /></svg><span>SolarTrust AI<small>Understand. Predict. Optimize.</small></span></Link>
      <nav aria-label="Pages">{NAV.map(([g, x]) => <div className="group" key={g}><h2>{g}</h2>{x.map(([to, n, Icon]) => <NavLink key={to} to={to}><Icon size={18} aria-hidden />{n}{to === '/fault-detection' && !!inc.data?.total && <span className="count" title="New high-severity incidents">{inc.data.total}</span>}</NavLink>)}</div>)}</nav>
      <div className="side-foot"><Link to="/demo">Demonstration panel</Link><Link to="/assessment/overview">Half-hour assessment</Link><Link to="/story">Project story</Link></div></aside>
    <div className="content"><header className="top">
      <button className="menu" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(!open)}><Menu size={20} /></button>
      <label>Plant<select value={plant.id} onChange={(e) => { setPlant(Number(e.target.value)) }}>{plants.filter((p) => !p.archived).map((p) => <option key={p.id} value={p.id}>{p.name}{p.synthetic ? ' (synthetic)' : ''}</option>)}</select></label>
      {SOURCE.includes(path) && <label>Data source<select value={source} onChange={(e) => setSource(e.target.value as Source)}>{SOURCES.map((s) => <option key={s} value={s}>{SRC[s]}</option>)}</select></label>}
      {DATES.includes(path) && plant.hourly && <Range />}
      <span className="mode" title="Measured data covers January 2019 to October 2023">{plant.hourly ? 'Archived measurements, 2019 to 2023' : plant.synthetic ? 'Synthetic plant' : 'Your plant'}</span>
      <button className="icon" aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} title={theme === 'dark' ? 'Light theme' : 'Dark theme'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}</button></header>
      <main id="main" tabIndex={-1}>{notice && <p className="banner warn" role="status">{notice} <button className="link" onClick={clearNotice}>Dismiss</button></p>}{plant.synthetic && !['/integrations', '/plants', '/assessment'].includes(path) && <p className="banner" role="note">Synthetic teaching plant: nothing here is a real observation.</p>}
        <Suspense fallback={<Loading />}><Outlet /></Suspense></main></div></div>
}
function SignIn({ error, retry }: { error: Error; retry: () => void }) {
  const [t, setT] = useState(''), sign = error instanceof ApiError && error.code === 'sign_in'
  return <main className="solo"><div className="panel"><h1>SolarTrust AI</h1><p className="err" role="alert">{error.message}</p>{sign ? <form className="row" onSubmit={(e) => { e.preventDefault(); setToken(t); retry() }}><label>Access token<input type="password" autoComplete="off" value={t} onChange={(e) => setT(e.target.value)} /></label><button className="primary">Continue</button></form> : <button onClick={retry}>Try again</button>}</div></main>
}

/** Keeps links from earlier versions working: /?page=evidence&run=... */
function Start() {
  const [q] = useSearchParams(), p = q.get('page') as keyof typeof PATHS | null, run = q.get('run')
  return <Navigate replace to={p && PATHS[p] ? PATHS[p] + (run ? `?run=${run}` : '') : run ? `/assessment/overview?run=${run}` : '/dashboard'} />
}
const With = ({ C }: { C: 'history' | 'half' | 'labels' | 'library' | 'import' | 'story' | 'published' }) => {
  const { plant, plants, setPlant } = useApp(), go = useGo(), nav = useNavigate(), run = useCurrentRun()
  if (!plant) return null
  switch (C) {
    case 'history': return <Explorer key={plant.id} plant={plant} go={go} />
    case 'half': return <Experiments key={plant.id} plant={plant} />
    case 'labels': return <Labels key={plant.id} plant={plant} go={go} />
    case 'library': return <Library plant={plant} />
    case 'story': return <Home plants={plants} go={go} />
    case 'import': return <Connect plant={plant} open={(id) => void nav(`/assessment/overview?run=${id}`)} onPlant={setPlant} />
    case 'published': return run.data?.status === 'succeeded' ? <Model run={run.data} /> : <Loading what="Loading model evaluation" />
  }
}
const Missing = () => <div className="panel empty"><h1>This page does not exist</h1><p>The address may be from an older version.</p><div className="row"><Link className="btn primary" to="/dashboard">Go to the dashboard</Link><OpenCase /></div></div>

export function App() {
  return <BrowserRouter><AppState><Routes><Route path="/" element={<Start />} /><Route element={<Shell />}>
    <Route path="/dashboard" element={<Dashboard />} /><Route path="/plants" element={<Plants />} /><Route path="/geospatial" element={<Geospatial />} /><Route path="/monitoring" element={<Monitoring />} />
    <Route path="/digital-twin" element={<Twin />} /><Route path="/forecasting" element={<Forecasting />} /><Route path="/fault-detection" element={<Faults />} /><Route path="/fault-detection/labels" element={<With C="labels" />} /><Route path="/explainability" element={<Explainability />} />
    <Route path="/financial" element={<Financial />} /><Route path="/degradation" element={<Degradation />} /><Route path="/maintenance" element={<Maintenance />} /><Route path="/simulator" element={<Simulator />} />
    <Route path="/research-lab" element={<Lab />} /><Route path="/research-lab/history" element={<With C="history" />} /><Route path="/research-lab/half-hour" element={<With C="half" />} /><Route path="/research-lab/published" element={<With C="published" />} /><Route path="/research-lab/data" element={<With C="library" />} />
    <Route path="/copilot" element={<Copilot />} /><Route path="/reports" element={<Reports />} /><Route path="/integrations" element={<Integrations />} /><Route path="/integrations/import" element={<With C="import" />} />
    <Route path="/demo" element={<Demo />} /><Route path="/story" element={<With C="story" />} /><Route path="/assessment/*" element={<Assessment />} /><Route path="*" element={<Missing />} /></Route></Routes></AppState></BrowserRouter>
}
