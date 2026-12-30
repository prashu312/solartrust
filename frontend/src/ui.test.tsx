import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { type ReactNode, useState } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import { api, qs } from './api'
import { Job, Load, NumField, Slide, SourcePick, Table, useApi } from './ui'
import { money, num, signed, when } from './util'

afterEach(cleanup)
const Wrap = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>
const reply = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }))

test('missing numbers are never shown as zero', () => {
  expect(num(null)).not.toContain('0')
  expect(money(null, 'USD')).not.toContain('0')
  expect(num(4794.24, 2)).toBe('4,794.24')
  expect(signed(-3.2, 1)).toBe('−3.2')
})

test('times are shown in plant time, not browser time', () => {
  expect(when('2019-06-15T19:00:00Z', 'America/Los_Angeles')).toBe('15 Jun 2019, 12:00')
})

test('query strings leave out empty values', () => {
  expect(qs({ a: 1, b: '', c: undefined, d: 'x y' })).toMatch(/^\??a=1&d=x(\+|%20)y$/)
})

test('server errors become readable messages', async () => {
  vi.stubGlobal('fetch', () => reply({ error: { code: 'bad', message: 'The dates are reversed.' } }, 422))
  await expect(api('/x')).rejects.toThrow('The dates are reversed.')
})

function Data() { const q = useApi('/thing'); return <Load q={q} what="Reading">{(d: { v: number }) => <p>Value {d.v}</p>}</Load> }
test('a page shows loading, then data', async () => {
  let go: (r: Response) => void = () => undefined
  vi.stubGlobal('fetch', () => new Promise<Response>((r) => { go = r }))
  render(<Wrap><Data /></Wrap>)
  expect(screen.getByText(/Reading/)).toBeTruthy()
  await act(async () => go(new Response('{"v":7}', { headers: { 'content-type': 'application/json' } })))
  expect(await screen.findByText('Value 7')).toBeTruthy()
})
test('a failed page explains itself and can try again', async () => {
  let n = 0
  vi.stubGlobal('fetch', () => n++ ? reply({ v: 9 }) : reply({ error: { code: 'x', message: 'No hourly record.' } }, 409))
  render(<Wrap><Data /></Wrap>)
  expect((await screen.findByRole('alert')).textContent).toContain('No hourly record.')
  fireEvent.click(screen.getByRole('button'))
  expect(await screen.findByText('Value 9')).toBeTruthy()
})

test('sliders and number fields report changes and keep their labels', () => {
  const seen: unknown[] = []
  const Form = () => { const [v, s] = useState(20), [t, u] = useState('5'); return <><Slide label="Tilt" value={v} set={(x) => { seen.push(x); s(x) }} min={0} max={60} unit="°" /><NumField label="Budget" value={t} set={(x) => { seen.push(x); u(x) }} min={0} /></> }
  render(<Form />)
  fireEvent.change(screen.getByRole('slider', { name: /Tilt/ }), { target: { value: '35' } })
  fireEvent.change(screen.getByLabelText(/Budget/), { target: { value: '90' } })
  expect(seen).toEqual([35, '90'])
})

test('source choice names every source', () => {
  const f = vi.fn()
  render(<SourcePick value="nsrdb" onChange={f} />)
  fireEvent.click(screen.getByRole('radio', { name: 'NASA POWER' }))
  expect(f).toHaveBeenCalledWith('nasa')
  expect(screen.getAllByRole('radio')).toHaveLength(3)
})

test('empty tables say so', () => {
  render(<Table head={['A']} rows={[]} empty="Nothing recorded yet." />)
  expect(screen.getByText('Nothing recorded yet.')).toBeTruthy()
})

test('a running job shows progress and can be cancelled', async () => {
  const calls: string[] = []
  vi.stubGlobal('fetch', (u: string, o?: RequestInit) => { calls.push(`${o?.method ?? 'GET'} ${u}`); return reply({ id: 'j1', title: 'Study', status: 'running', progress: 40, stage: 'Fitting', log: [], attempts: 1 }) })
  render(<Wrap><Job id="j1" /></Wrap>)
  fireEvent.click(await screen.findByRole('button', { name: /Cancel|Stop/ }))
  await waitFor(() => expect(calls.some((c) => c.startsWith('POST') && c.endsWith('/jobs/j1/cancel'))).toBe(true))
})
