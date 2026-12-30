import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from './base'
import { ROOT } from './seed'

const row = (page: import('@playwright/test').Page, name: string | RegExp) => page.getByRole('row', { name }).first()

test('five-minute demonstration, start to reset', async ({ page }) => {
  await page.goto('/?page=overview')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Half-hour assessment')
  await expect(page.getByRole('heading', { name: 'Farm Solar Array, Arbuckle CA (PVDAQ 2107)' })).toBeVisible()
  await expect(page.locator('.badge')).toHaveText('Historical replay')
  await expect(page.getByText('100.0% of daylight intervals compared')).toBeVisible()
  await expect(page.locator('.charts canvas')).toHaveCount(2)
  const measured = await row(page, /^Measured energy/).textContent()

  // Cloudy interval
  await page.getByRole('link', { name: 'Evidence', exact: true }).click()
  await page.getByLabel('Interval start, plant local time').fill('2022-09-18T12:00')
  await expect(page.getByText('18 Sep 2022, 12:00, 30 minutes')).toBeVisible()
  await expect(page.getByText('Physics estimate, AC')).toBeVisible()
  await page.getByLabel('Question').fill('Was sunlight also low this day?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.locator('.answer')).toContainText('On 2022-09-18')

  // Scenario
  await page.getByRole('link', { name: 'Scenario', exact: true }).click()
  await expect(page.getByLabel('Day')).toHaveValue('2022-09-13')
  await page.getByRole('button', { name: 'Create scenario' }).click()
  await expect(page.getByText(/^Yes\. 13 Sep 2022, 10:00 is now flagged/)).toBeVisible()
  await expect(page.locator('.banner').first()).toContainText('Simulated')

  // Evidence and tariff on the scenario
  await page.getByRole('link', { name: 'Evidence', exact: true }).click()
  await page.getByRole('button', { name: 'Why was this day flagged?' }).click()
  await expect(page.locator('.answer')).toContainText('Next check')
  await page.getByRole('link', { name: 'Overview', exact: true }).click()
  const model = (await (await page.request.get(`/api/v1/runs/${new URL(page.url()).searchParams.get('run')}`)).json()).model_id
  await page.getByLabel('Tariff, USD per kWh').fill('0.2')
  await page.getByRole('button', { name: 'Update tariff' }).click()
  await expect(page.getByText('Entered by the user for this run')).toBeVisible()
  const id = new URL(page.url()).searchParams.get('run')
  const run = await (await page.request.get(`/api/v1/runs/${id}`)).json()
  expect(run.model_id).toBe(model)

  // Exports
  const [pdf] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download PDF report' }).click()])
  expect(pdf.suggestedFilename()).toMatch(/^solartrust_SIMULATED_.*\.pdf$/)
  expect(readFileSync((await pdf.path())!).subarray(0, 5).toString()).toBe('%PDF-')
  const [csv] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download interval CSV' }).click()])
  const lines = readFileSync((await csv.path())!, 'utf8').trim().split('\r\n')
  const h = lines[0].replace(/^\uFEFF/, '').split(','), at = (n: string) => h.indexOf(n)
  const sum = lines.slice(1).map((l) => l.split(',')).filter((c) => c[at('included_in_totals')] === 'True').reduce((a, c) => a + Number(c[at('measured_kwh')]), 0)
  await expect(row(page, /^Measured energy/)).toContainText(Math.round(sum).toLocaleString('en-US'))

  // Reset
  await page.getByRole('button', { name: 'Reset demo' }).click()
  await expect(page.getByText('Demo reset.')).toBeVisible()
  await expect(row(page, /^Measured energy/)).toHaveText(measured!)
  await expect(page.locator('.badge')).toHaveText('Historical replay')
})

test('real outage is one event and can be traced', async ({ page }) => {
  await page.goto('/?page=overview')
  await page.getByRole('combobox', { name: 'Assessment' }).selectOption({ label: '10 Feb 2022 to 14 Mar 2022: 1 event' })
  await page.getByRole('button', { name: /18 Feb 2022, 13:00 to 7 Mar 2022, 11:30|18 Feb 2022, 13:00 to 7 Mar 2022, 11:00/ }).click()
  await expect(page.getByText('18 Feb 2022, 13:00, 30 minutes')).toBeVisible()
  await expect(page.getByText(/Zero output for \d+ valid intervals/)).toBeVisible()
})

test('model tab reports results that go against the learned model', async ({ page }) => {
  await page.goto('/?page=model')
  await expect(page.getByText(/raises fewer still/)).toBeVisible()
  await expect(page.getByRole('row', { name: /Mean absolute error/ })).toContainText('54.0 kW')
})

test('plant form, import wizard, not-connected inverter and offline weather', async ({ page }) => {
  await page.goto('/?page=import')
  await page.getByRole('button', { name: 'Add a plant' }).click()
  await page.getByLabel('Plant name').fill('College roof')
  await page.getByLabel('Inverter limit, kW AC').fill('5')
  await page.getByRole('button', { name: 'Save plant' }).click()
  await expect(page.getByRole('alert')).toContainText('between 0.5 and 3 times')
  await page.getByLabel('Inverter limit, kW AC').fill('80')
  await page.getByRole('button', { name: 'Save plant' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('College roof')
  await expect(page.getByText('Not connected')).toBeVisible()
  await page.getByRole('button', { name: 'Refresh weather' }).click()
  await expect(page.getByText('No earlier snapshot exists.')).toBeVisible()
  const f = (n: string) => join(ROOT, 'data/samples', n)
  await page.getByLabel('CSV file').setInputFiles(f('invalid_mixed_units.csv'))
  await page.getByRole('button', { name: 'Check file' }).click()
  await expect(page.getByRole('alert')).toContainText('exactly one of')
  await page.getByLabel('CSV file').setInputFiles(f('invalid_rows.csv'))
  await page.getByRole('button', { name: 'Check file' }).click()
  await expect(page.getByText('Rejected: timestamp has no UTC offset')).toBeVisible()
  await page.getByLabel('CSV file').setInputFiles(f('valid_power.csv'))
  await page.getByRole('button', { name: 'Check file' }).click()
  await expect(page.getByText('288 of 288 rows accepted')).toBeVisible()
  await page.getByRole('button', { name: 'Save accepted rows' }).click()
  await expect(page.getByText('Readings saved as a new snapshot.')).toBeVisible()
  await expect(page.getByText('No weather data yet.')).toBeVisible()
})

test('synthetic plant is labelled, uses rupees and explains the missing model', async ({ page }) => {
  await page.goto('/?page=overview')
  await page.getByRole('combobox', { name: /^Plant/ }).selectOption({ label: 'Synthetic teaching rooftop, Bengaluru (synthetic)' })
  await expect(page.getByText('Synthetic fixture. Both feeds are computer generated')).toBeVisible()
  await expect(page.getByText('Learned estimate not shown.')).toBeVisible()
  await expect(row(page, /^Estimated revenue exposure/)).toContainText('₹')
})

test('keyboard, back button, live check offline, bad run link', async ({ page }) => {
  await page.goto('/?page=overview')
  await page.getByRole('link', { name: 'Evidence', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Inspect one interval' })).toBeVisible()
  await page.goBack()
  await page.getByRole('button', { name: 'Check live weather' }).click()
  await expect(page.getByText('There is no earlier snapshot to show.')).toBeVisible()
  await page.goto('/?page=overview&run=nope')
  await expect(page.getByRole('alert')).toContainText('does not exist')
  await page.getByRole('button', { name: 'Open the default assessment' }).click()
  await expect(page.locator('.badge')).toBeVisible()
})

test('home explains the problem with real data', async ({ page }) => {
  await page.goto('/?page=home')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Cloudy week, or broken plant?')
  await expect(page.locator('.carpet canvas')).toBeVisible()
  const kept = page.locator('.saving'), few = await kept.textContent()
  await page.getByRole('slider').fill('18')
  await expect(kept).toHaveText('0 kWh kept, worth $0.00')
  expect(few).not.toContain(' 0 kWh')
  await page.getByRole('button', { name: 'Inspect this outage' }).click()
  await expect(page.getByRole('combobox', { name: 'Assessment' })).toContainText('10 Feb 2022')
  await expect(page.getByText('Zero output, 174.0 daylight hours')).toBeVisible()
})

test('history: pick a day and assess it', async ({ page }) => {
  await page.goto('/?page=history')
  await page.getByRole('button', { name: /^3 Dec 2022/ }).click()
  await expect(page.locator('.picked')).toContainText('measured 0 kWh')
  await page.getByRole('radio', { name: 'Sunlight' }).check()
  await page.getByRole('button', { name: 'Assess the days around it' }).click()
  await expect(page.getByText('28 Nov 2022 to 8 Dec 2022, plant local dates')).toBeVisible()
})

test('experiment lab stores a repeatable result', async ({ page }) => {
  await page.goto('/?page=experiments')
  await page.getByRole('button', { name: 'How small a loss can each rule catch?' }).click()
  await page.getByRole('button', { name: 'Run experiment' }).click()
  await expect(page.getByText('Repeat or cite this')).toBeVisible({ timeout: 35_000 })
  await page.getByRole('radio', { name: '10%' }).check()
  await expect(page.locator('.cite')).toContainText('seed 20240611')
  const [csv] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Download results CSV' }).click()])
  expect(readFileSync((await csv.path())!, 'utf8').trim().split('\r\n')).toHaveLength(19)
  await page.getByLabel('Injected losses, %').fill('0')
  await page.getByRole('button', { name: 'Run experiment' }).click()
  await expect(page.getByRole('alert')).toContainText('1 to 100 percent')
})

test('event labels build a false-alarm share', async ({ page }) => {
  await page.goto('/?page=labels')
  await expect(page.getByText(/^1 of \d+ events labelled/)).toBeVisible()
  const first = page.locator('.events article').first()
  await first.getByLabel('Evidence or note').fill('Checked against the log')
  await first.getByLabel('What happened').selectOption('normal')
  await expect(page.getByText(/^2 of \d+ events labelled\. 50% of labelled/)).toBeVisible()
  await page.reload()
  await expect(page.locator('.events article').first().getByLabel('Evidence or note')).toHaveValue('Checked against the log')
})

test('theme choice is remembered', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

for (const [w, h] of [[390, 844], [1024, 768]] as const)
  test(`no sideways page scroll at ${w} px`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    for (const t of ['home', 'overview', 'evidence', 'scenario', 'history', 'experiments', 'labels', 'model', 'import', 'library']) {
      await page.goto(`/?page=${t}`)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), t).toBeLessThanOrEqual(0)
    }
  })
