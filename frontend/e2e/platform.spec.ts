import { readFileSync } from 'node:fs'
import { expect, test } from './base'

const PAGES: [string, string][] = [['dashboard', 'Executive dashboard'], ['plants', 'Plant management'], ['geospatial', 'Geospatial intelligence'], ['monitoring', 'Live monitoring'], ['digital-twin', 'Interactive digital twin'], ['forecasting', 'Energy forecasting'], ['fault-detection', 'AI fault detection'], ['explainability', 'Explainable AI'], ['financial', 'Financial intelligence'], ['degradation', 'Degradation and remaining performance'], ['maintenance', 'Predictive maintenance'], ['simulator', 'What-if simulator'], ['research-lab', 'Advanced AI research laboratory'], ['copilot', 'AI copilot'], ['reports', 'Reports and auditing'], ['integrations', 'Data and integrations']]

for (const half of [0, 1]) test(`pages open directly, survive refresh and log no errors, part ${half + 1}`, async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('response', (r) => { if (r.status() >= 500) errors.push(`${r.status()} ${r.url()}`) })
  for (const [path, title] of PAGES.slice(half * 8, half * 8 + 8)) {
    await page.goto(`/${path}`)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
    await page.reload()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
    await expect(page.locator('.loading')).toHaveCount(0, { timeout: 20_000 })
    await expect(page.locator('main [role=alert]')).toHaveCount(0)
  }
  expect(errors).toEqual([])
})

test('sidebar reaches all pages and the back button returns', async ({ page }) => {
  await page.goto('/dashboard')
  const links = page.locator('aside nav a')
  await expect(links).toHaveCount(16)
  await links.filter({ hasText: 'Financial' }).click()
  await expect(page).toHaveURL(/\/financial/)
  await page.goBack()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Executive dashboard')
})

test('going back right after a click returns to the page before', async ({ page }) => {
  // The gap between the click and the address correction is a few milliseconds, so it is tried many times
  for (let i = 0; i < 25; i++) {
    await page.goto('/dashboard')
    await page.locator('aside nav a', { hasText: 'Financial' }).waitFor()
    await page.evaluate((ms) => { [...document.querySelectorAll<HTMLElement>('aside nav a')].find((x) => x.innerText.includes('Financial'))!.click(); setTimeout(() => history.back(), ms) }, i % 5)
    await expect(page).toHaveURL(/\/dashboard/)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Executive dashboard')
  }
})

test('changing dates changes the dashboard, down to the verified day', async ({ page }) => {
  await page.goto('/dashboard?start=2022-01-01&end=2022-12-31')
  await expect(page.getByText('1,377,667 kWh')).toBeVisible()
  await page.getByRole('button', { name: /Open verified research case/ }).click()
  await expect(page.locator('.stats').first()).toContainText('4,794')
  await expect(page).toHaveURL(/2019-06-15/)
  await page.reload()
  await expect(page.locator('.stats').first()).toContainText('4,794')
})

test('inspector shows original values and flags filled samples', async ({ page }) => {
  await page.goto('/integrations?at=2019-06-15T12:00')
  await expect(page.getByText('612.80 kW').first()).toBeVisible()
  await expect(page.getByText(/filled by the provider/).first()).toBeVisible()
  await page.getByRole('button', { name: 'Verify all checksums now' }).click()
  await expect(page.getByText(/62 of 62 files match/)).toBeVisible({ timeout: 20_000 })
})

test('replay plays, pauses, steps and resets', async ({ page }) => {
  await page.goto('/monitoring')
  const clock = page.locator('.clock')
  await expect(clock).not.toBeEmpty()
  const first = await clock.textContent()
  await page.getByRole('button', { name: /^(Play|Start|Resume)/ }).click()
  await expect(clock).not.toHaveText(first!, { timeout: 8000 })
  await page.getByRole('button', { name: /^Pause/ }).click()
  const at = await clock.textContent()
  await page.waitForTimeout(1300)
  await expect(clock).toHaveText(at!)
  await page.getByRole('button', { name: /^Reset/ }).click()
  await expect(clock).toHaveText('15 Jun 2019, 00:00')
})

test('digital twin answers to a slider and has a 2D view', async ({ page }) => {
  await page.goto('/digital-twin')
  const stat = page.locator('.stats').first(), before = await stat.textContent()
  await page.getByRole('slider', { name: /Shaded share/ }).fill('40')
  await expect(stat).not.toHaveText(before!)
  await page.getByLabel('Simple 2D view').check()
  await expect(page.locator('.flat')).toBeVisible()
})

test('a simulated 30% fault is found and the original is untouched', async ({ page }) => {
  await page.goto('/fault-detection')
  await expect(page.getByRole('button', { name: 'Inject fault' })).toBeEnabled({ timeout: 40_000 })              // the first visit searches the whole record
  await page.getByRole('button', { name: 'Inject fault' }).click()
  await expect(page.getByText(/^Detected \d+ hours? after/)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('Simulated copy')).toBeVisible()
})

test('incident becomes a task, the optimizer schedules it', async ({ page }) => {
  await page.goto('/maintenance')
  await page.getByRole('button', { name: 'Create task' }).first().click()
  await expect(page.getByRole('button', { name: 'Edit' })).toHaveCount(1)
  await page.getByRole('button', { name: 'Edit' }).click()
  await page.getByLabel(/Expected recovery/).fill('200')
  await page.getByRole('button', { name: 'Save task' }).click()
  await page.getByRole('button', { name: 'Calculate schedule' }).click()
  await expect(page.getByText(/The optimized plan completes 1 task/)).toBeVisible()
  await page.getByRole('button', { name: 'Apply this schedule' }).click()
  await expect(page.getByText('Tasks scheduled.')).toBeVisible()
  await page.goto('/demo')
  await page.getByRole('button', { name: 'Reset demonstration' }).click()
  await expect(page.getByText(/Demonstration reset/)).toBeVisible()
  await page.goto('/maintenance')
  await expect(page.getByText(/No tasks yet/)).toBeVisible()
})

test('simulator runs, saves and repeats Monte Carlo', async ({ page }) => {
  await page.goto('/simulator')
  await page.getByRole('button', { name: 'Dust builds up, 8%' }).click()
  await page.getByRole('button', { name: 'Run simulation' }).click()
  await expect(page.locator('.stats').first()).toContainText('−7.2%')
  await page.getByRole('button', { name: 'Save scenario' }).click()
  await expect(page.getByRole('row', { name: /Dust builds up/ })).toBeVisible()
  const mc = page.getByRole('button', { name: 'Run Monte Carlo' }), line = page.getByText(/^In 80% of draws/)
  await mc.click()
  const a = await line.textContent()
  await mc.click()
  await expect(line).toHaveText(a!)
})

test('research: results, then a new experiment with exports', async ({ page }) => {
  test.setTimeout(150_000)                                    // nine models are trained; a small test computer needs over a minute
  await page.goto('/research-lab')
  await expect(page.getByRole('heading', { name: 'Blind test on 2024 and 2025' })).toBeVisible()
  await page.getByRole('button', { name: 'New experiment', exact: true }).click()
  await page.getByLabel('Name').fill('Browser test')
  await page.getByRole('button', { name: 'Start experiment' }).click()
  const csv = page.getByRole('button', { name: 'Results CSV' }).or(page.getByRole('link', { name: 'Results CSV' }))
  await expect(csv).toBeVisible({ timeout: 90_000 })
  const [f] = await Promise.all([page.waitForEvent('download'), csv.click()])
  expect(readFileSync((await f.path())!, 'utf8')).toContain('Physics + XGBoost residual')
})

test('copilot answers with evidence', async ({ page }) => {
  await page.goto('/copilot')
  await page.getByLabel('Question').fill('How much electricity was generated on June 15, 2019?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.locator('.reply')).toContainText('4,794')
  await page.locator('.reply summary').click()
  await expect(page.locator('.reply pre')).toBeVisible()
})

test('report preview and PDF download', async ({ page }) => {
  await page.goto('/reports')
  await page.getByRole('button', { name: 'Generate report' }).click()
  await expect(page.locator('.preview')).toContainText('1,377,667')
  const pdf = page.getByRole('button', { name: 'PDF', exact: true }).or(page.getByRole('link', { name: 'PDF', exact: true }))
  const [f] = await Promise.all([page.waitForEvent('download'), pdf.click()])
  expect(readFileSync((await f.path())!).subarray(0, 5).toString()).toBe('%PDF-')
})

test('links carry plant, source and dates; back, forward and refresh agree', async ({ page, context }) => {
  await page.goto('/degradation?plant=2107&source=nasa&start=2021-01-01&end=2021-12-31')
  const src = page.getByRole('combobox', { name: 'Data source' }), plant = page.getByRole('combobox', { name: /^Plant/ })
  await expect(src).toHaveValue('nasa')
  await src.selectOption('ground')
  await expect(page).toHaveURL(/source=ground/)
  await page.reload()
  await expect(src).toHaveValue('ground')
  await page.goBack()
  await expect(src).toHaveValue('nasa')
  await page.goForward()
  await expect(src).toHaveValue('ground')
  const copy = await context.newPage()
  await copy.goto(page.url())
  await expect(copy.getByRole('combobox', { name: 'Data source' })).toHaveValue('ground')
  await copy.close()
  await plant.selectOption({ label: 'Synthetic teaching rooftop, Bengaluru (synthetic)' })
  await expect(page).toHaveURL(/plant=2(&|$)/)
  await page.reload()
  await expect(plant).toHaveValue('2')
  await expect(page.getByText('No hourly dataset for this plant').first()).toBeVisible()
  await page.goBack()
  await expect(plant).toHaveValue('1')
})

test('a wrong link says what was wrong and shows valid data', async ({ page }) => {
  await page.goto('/dashboard?plant=999&source=moon&start=2022-13-01&end=2022-12-31')
  await expect(page.getByText(/plant 999 is not available.*dates are not valid.*moon is unknown/)).toBeVisible()
  await expect(page).toHaveURL(/plant=2107.*source=nsrdb.*start=2022-01-01/)
  await expect(page.locator('.stats').first()).toBeVisible()
})

for (const model of ['ridge', 'forest']) test(`activating ${model} keeps forecasts, explanations and pages working`, async ({ page }) => {
  await page.goto('/research-lab?tab=models')
  const train = page.locator('.panel', { hasText: 'Train a new version' })
  await train.getByLabel('Model').selectOption(model)
  await train.getByLabel('Activate when finished').check()
  await train.getByRole('button', { name: 'Train' }).click()
  await expect(train.getByText('succeeded', { exact: true })).toBeVisible({ timeout: 40_000 })
  await page.goto('/explainability?source=nsrdb')
  await expect(page.getByText(model === 'ridge' ? /Method: Coefficient contributions, exact/ : /Method: Shapley values by sampling, approximate/)).toBeVisible({ timeout: 30_000 })
  await page.goto('/dashboard?start=2022-01-01&end=2022-12-31')
  await expect(page.getByText('1,377,667 kWh')).toBeVisible()
  await page.goto('/research-lab?tab=models')
  await page.getByRole('row', { name: /NSRDB v1 / }).getByRole('button', { name: 'Activate' }).click()
  await expect(page.getByRole('row', { name: /NSRDB v1 / }).getByText('Active')).toBeVisible()
})

test('downtime gives one total for months and year', async ({ page }) => {
  await page.goto('/simulator')
  await page.getByRole('slider', { name: 'Days offline' }).fill('30')
  await page.getByRole('button', { name: 'Run simulation' }).click()
  const months = page.getByRole('row', { name: /Sum of the twelve months/ })
  await expect(months).toBeVisible()
  const total = (await page.locator('.stats').first().textContent())!.match(/With changes([\d,]+) kWh/)![1]
  await expect(months).toContainText(total)
  await expect(page.getByRole('row', { name: /Lost while offline/ })).not.toContainText('0 0')
})

test('financial page explains its projection and leaves missing hours out', async ({ page }) => {
  await page.goto('/financial?start=2023-05-01&end=2023-05-31')
  await expect(page.getByText(/Projected yearly energy/)).toContainText('cover only part of a year')
  await expect(page.getByText(/confirmed loss/).first()).toBeVisible()
})

test('all experiments, their origin and the quality rule are visible', async ({ page }) => {
  await page.goto('/research-lab?tab=all&experiment=e16_complete_days')
  await expect(page.getByRole('heading', { name: 'Complete against partial days' })).toBeVisible()
  await expect(page.getByText('Git commit')).toBeVisible()
  await page.getByRole('button', { name: 'Reproducibility' }).click()
  await expect(page.getByRole('row', { name: /e05_substitution/ })).toBeVisible()
  await page.getByRole('button', { name: 'New experiment', exact: true }).click()
  await page.getByLabel('Research task').selectOption('flags')
  await expect(page.getByRole('checkbox', { name: /provider-filled/ })).toBeDisabled()
  await expect(page.getByText(/needs both/)).toBeVisible()
})

test('copilot calculates for the asked year and labels benchmarks', async ({ page }) => {
  await page.goto('/copilot')
  const ask = async (q: string) => { await page.getByLabel('Question').fill(q); await page.getByRole('button', { name: 'Ask', exact: true }).click() }
  await ask('Which source performed best in 2020?')
  await expect(page.locator('.reply').last()).toContainText('For 2020-01-01 to 2020-12-31')
  await ask('Which satellite data source performed better?')
  await expect(page.locator('.reply').last()).toContainText('Fixed research benchmark')
})

for (const [w, h] of [[1920, 1080], [1366, 768], [768, 1024], [390, 844]] as const) test(`16 pages fit ${w} x ${h}`, async ({ page }) => {
  await page.setViewportSize({ width: w, height: h })
  for (const [path] of PAGES) {
    await page.goto(`/${path}`)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page.locator('.loading')).toHaveCount(0, { timeout: 20_000 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
})

test('demo readiness passes offline', async ({ page }) => {
  await page.goto('/demo')
  await page.getByRole('button', { name: 'Check everything' }).click()
  await expect(page.getByText('Ready for an offline demonstration.')).toBeVisible({ timeout: 40_000 })
})

test('phone menu opens and leads to a page', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/dashboard')
  await page.locator('.menu').click()
  await page.locator('aside nav a', { hasText: 'Reports' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Reports and auditing')
})
