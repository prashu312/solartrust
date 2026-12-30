import '@fontsource-variable/archivo/wdth.css'
import '@fontsource/noto-sans/400.css'
import '@fontsource/noto-sans/600.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './style.css'

// networkMode 'always': the API is on this machine, so work continues when the laptop is offline.
const client = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 60_000, networkMode: 'always', refetchOnWindowFocus: false }, mutations: { networkMode: 'always' } } })
createRoot(document.getElementById('root')!).render(<StrictMode><QueryClientProvider client={client}><App /></QueryClientProvider></StrictMode>)
