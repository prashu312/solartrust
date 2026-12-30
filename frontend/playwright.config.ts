import { defineConfig } from '@playwright/test'

// Uses an installed Chrome, so no browser download is needed. Set PW_CHANNEL=msedge for Edge, or PW_CHANNEL= to use Playwright's own Chromium.
export default defineConfig({
  testDir: 'e2e', fullyParallel: true, workers: 3, timeout: 60_000, expect: { timeout: 15_000 }, globalSetup: './e2e/seed.ts', reporter: 'list', outputDir: '../.cache/pw',
  use: { channel: process.env.PW_CHANNEL ?? 'chrome', actionTimeout: 10_000, viewport: { width: 1366, height: 768 }, trace: 'retain-on-failure' },
})
