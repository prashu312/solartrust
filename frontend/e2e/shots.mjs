// Screenshots of every page from a running server: node e2e/shots.mjs [url] [only,...]
import { chromium } from '@playwright/test'
const url = process.argv[2] ?? 'http://127.0.0.1:8000', only = process.argv[3]?.split(','), out = new URL('../../docs/screenshots/', import.meta.url).pathname.replace(/^\/(\w:)/, '$1')
const b = await chromium.launch({ channel: process.env.PW_CHANNEL ?? 'chrome', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
let bad = 0
const shot = async (n, path, prep, o = {}) => {
  if (only && !only.includes(n)) return
  const p = await b.newPage({ viewport: { width: 1366, height: 768 } })
  const say = (t) => { bad++; console.log(n, 'ERROR', t.slice(0, 300)) }
  p.on('pageerror', (e) => say(e.message)); p.on('console', (m) => m.type() === 'error' && say(m.text()))
  if (o.dark) await p.addInitScript(() => localStorage.setItem('solartrust-theme', 'dark'))
  try { await p.goto(url + path); await p.locator('h1').first().waitFor(); await p.locator('.loading').first().waitFor({ state: 'detached', timeout: 30000 }).catch(() => say('still loading')); await prep?.(p); await p.waitForTimeout(700); await p.evaluate(() => scrollTo(0, 0)); const h = await p.evaluate(() => document.documentElement.scrollHeight); await p.screenshot({ path: `${out}${n}.png`, fullPage: true, ...(h > 4000 ? { clip: { x: 0, y: 0, width: 1366, height: 2600 } } : {}) }) } catch (e) { say(e.message) }
  await p.close()
}
const D = '?start=2019-06-15&end=2019-06-15', Y = '?start=2022-01-01&end=2022-12-31', click = (t) => async (p) => { await p.getByRole('button', { name: t }).first().click() }
const jobs = [
  ['01-dashboard', '/dashboard' + Y], ['01-dashboard-june-15', '/dashboard' + D], ['01-dashboard-dark', '/dashboard' + Y, null, { dark: true }], ['02-plants', '/plants'], ['03-geospatial', '/geospatial' + Y, (p) => p.waitForTimeout(2500)], ['04-monitoring', '/monitoring'],
  ['05-digital-twin', '/digital-twin', (p) => p.waitForTimeout(3000)], ['06-forecasting', '/forecasting'], ['07-fault-detection', '/fault-detection' + Y, async (p) => { await p.getByRole('button', { name: 'Inject fault' }).click(); await p.getByText(/^(Detected|Not detected)/).waitFor() }], ['08-explainability', '/explainability' + Y, (p) => p.waitForTimeout(1500)],
  ['09-financial', '/financial' + Y], ['10-degradation', '/degradation'], ['11-maintenance', '/maintenance'], ['12-simulator', '/simulator', async (p) => { await click('Dust builds up, 8%')(p); await click('Run simulation')(p); await p.getByText('Month by month').waitFor(); await click('Run Monte Carlo')(p); await p.getByText(/^In 80% of draws/).waitFor() }],
  ['13-research-lab', '/research-lab'], ['13-research-builder', '/research-lab?tab=new'], ['14-copilot', '/copilot', async (p) => { await click('Which satellite data source performed better?')(p); await p.locator('.reply').waitFor() }], ['15-reports', '/reports' + Y, async (p) => { await click('Generate report')(p); await p.locator('.preview').waitFor() }],
  ['16-integrations', '/integrations?at=2019-06-15T12:00'], ['17-demo', '/demo'], ['18-assessment', '/assessment/overview'], ['19-story', '/story'],
]
for (let i = 0; i < jobs.length; i += 3) await Promise.all(jobs.slice(i, i + 3).map((j) => shot(...j)))
await b.close()
console.log(bad ? `${bad} problems` : 'no browser errors')
