import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import type { JobSummary } from '../api/client'

export function renderPage(ui: ReactElement, { route = '/' } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

type Handler = (url: URL, init: RequestInit | undefined) => unknown
export type Call = { method: string; path: string; query: string; body: unknown }

/** Replaces fetch with a fake API: `routes` maps "METHOD /path" to a handler; every call is recorded. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
    const url = new URL(input)
    const method = init?.method ?? 'GET'
    const path = decodeURIComponent(url.pathname)
    calls.push({ method, path, query: url.search, body: init?.body ? JSON.parse(String(init.body)) : undefined })
    const key = Object.keys(routes).find((k) => k === `${method} ${path}`)
    if (!key) return new Response(JSON.stringify({ detail: `no mock for ${method} ${path}` }), { status: 404 })
    const result = routes[key](url, init)
    if (result instanceof Response) return result
    return new Response(JSON.stringify(result), { status: 200, headers: { 'content-type': 'application/json' } })
  })
  return calls
}

export function summary(over: Partial<JobSummary> = {}): JobSummary {
  return {
    id: 'github:backend-br/vagas#1',
    title: 'Desenvolvedor Backend Júnior',
    company: 'Acme',
    url: 'https://example.com/1',
    source: 'backend-br/vagas',
    posted_at: '2026-11-30T00:00:00Z',
    first_seen: '2026-12-01T11:05:00Z',
    state: 'new',
    status: 'pass',
    score: 80,
    mode: 'remote',
    city: null,
    flags: ['remoto'],
    reasons: [],
    ...over,
  }
}

export const page = (items: JobSummary[]) => ({ items, total: items.length, limit: 25, offset: 0 })
