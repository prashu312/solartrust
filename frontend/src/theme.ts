import { useSyncExternalStore } from 'react'

export type Theme = 'dark' | 'light'
export const PALETTE = {
  dark: { ink: '#eef3fa', mute: '#a9b8cc', rule: '#2c3d5c', panel: '#14213a', ground: '#14a08f', nasa: '#e0702f', nsrdb: '#5b93f5', measured: '#ffffff', physics: '#d9772b', ml: '#4a8df0', sun: '#ffb627', original: '#7f8ea6', flag: 'rgba(255,92,92,.2)', band: 'rgba(74,141,240,.2)', tip: '#0b1526' },
  light: { ink: '#14202e', mute: '#4a5868', rule: '#dce3ea', panel: '#ffffff', ground: '#00897b', nasa: '#c2410c', nsrdb: '#1d4ed8', measured: '#111827', physics: '#b45309', ml: '#1d4ed8', sun: '#a16207', original: '#9aa3ad', flag: 'rgba(185,28,28,.13)', band: 'rgba(29,78,216,.14)', tip: '#ffffff' },
} as const
export type Colors = { [K in keyof (typeof PALETTE)['dark']]: string }

const subs = new Set<() => void>()
const read = (): Theme => { try { return localStorage.getItem('solartrust-theme') === 'dark' ? 'dark' : 'light' } catch { return 'light' } }
let theme: Theme = read()
document.documentElement.dataset.theme = theme
export function setTheme(t: Theme) {
  theme = t
  document.documentElement.dataset.theme = t
  try { localStorage.setItem('solartrust-theme', t) } catch { /* private window: the choice lasts until reload */ }
  subs.forEach((f) => f())
}
export const useTheme = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f) }, () => theme)
export const useColors = (): Colors => PALETTE[useTheme()]
