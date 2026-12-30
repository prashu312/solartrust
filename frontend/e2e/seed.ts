import { execFileSync } from 'node:child_process'
import { rmSync } from 'node:fs'
import { join, resolve } from 'node:path'

export const ROOT = resolve(import.meta.dirname, '../..')
export const PY = process.env.PYTHON ?? join(ROOT, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
export const SEED = join(ROOT, '.cache/e2e-seed')

/** Seed once from nothing (a clean start), then prove a second start changes nothing. */
export default function setup() {
  rmSync(SEED, { recursive: true, force: true })
  const env = { ...process.env, SOLARTRUST_DATA_DIR: SEED, SOLARTRUST_OFFLINE: '1' }
  const run = () => execFileSync(PY, [join(ROOT, 'scripts/solartrust.py'), 'prepare'], { env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
  if (!run().includes('baseline')) throw new Error('first start did not seed')
  if (!run().includes('already up to date')) throw new Error('second start seeded again')
}
