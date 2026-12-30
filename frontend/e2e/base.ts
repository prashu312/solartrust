import { test as base } from '@playwright/test'
import { spawn } from 'node:child_process'
import { cpSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { PY, ROOT, SEED } from './seed'

/** Each worker has its own server and database; external requests from the page are blocked and recorded. */
export const test = base.extend<{ outside: string[] }, { url: string }>({
  url: [async ({}, use, info) => {
    const port = 8110 + info.parallelIndex, dir = `${SEED}-w${info.parallelIndex}`
    rmSync(dir, { recursive: true, force: true })
    cpSync(SEED, dir, { recursive: true })
    const p = spawn(PY, ['-m', 'uvicorn', 'app.main:app', '--port', String(port), '--log-level', 'warning'], { cwd: join(ROOT, 'backend'), env: { ...process.env, SOLARTRUST_DATA_DIR: dir, SOLARTRUST_OFFLINE: '1' }, stdio: 'inherit' })
    const url = `http://127.0.0.1:${port}`
    for (let i = 0; ; i++) {
      if (await fetch(`${url}/api/v1/health`).then((r) => r.ok, () => false)) break
      if (i > 150) throw new Error('server did not start')
      await new Promise((r) => setTimeout(r, 200))
    }
    await use(url)
    p.kill()
  }, { scope: 'worker', timeout: 60_000 }],
  baseURL: async ({ url }, use) => use(url),
  outside: [async ({ context, url }, use) => {
    const seen: string[] = []
    await context.route((u) => !u.href.startsWith(url), (r) => { seen.push(r.request().url()); return r.abort() })
    await use(seen)
    if (seen.length) throw new Error(`page asked for external addresses: ${seen.join(', ')}`)
  }, { auto: true }],
})
export { expect } from '@playwright/test'
