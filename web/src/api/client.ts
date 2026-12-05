/**
 * A small typed client for the job-agent API. The types come from the API's OpenAPI schema
 * (`npm run gen:api` regenerates src/api/schema.ts), so a backend change shows up as a type error here.
 */
import { readSse } from '../lib/sse'
import type { components, paths } from './schema'

type Schemas = components['schemas']
export type JobSummary = Schemas['JobSummary']
export type Job = Schemas['Job']
export type Application = Schemas['Application']
export type KeywordHit = Schemas['KeywordHit']
export type JobState = Schemas['StateChange']['state']
export type Page = Schemas['Page_JobSummary_']
export type MarketStats = Schemas['MarketStats']
export type SkillCount = Schemas['SkillCount']
export type Health = Schemas['Health']
export type ChatMessage = Schemas['ChatMessage']
export type ChatReply = Schemas['ChatReply']
export type JobsQuery = NonNullable<paths['/jobs']['get']['parameters']['query']>

// Dev (npm run dev on :5173): call the API on :8000 directly (CORS allows it).
// Built (npm run build): the API serves the dashboard itself, so requests go to the same origin ('').
export const API_URL: string = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(API_URL + path, { ...init, headers: { 'content-type': 'application/json', ...init?.headers } })
  if (!res.ok) {
    const body: unknown = await res.json().catch(() => null)
    const detail = body && typeof body === 'object' && 'detail' in body ? String(body.detail) : res.statusText
    throw new ApiError(res.status, detail)
  }
  return res
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T
}

/** What POST /chat/stream sends, in order: tokens and tool names while the agent works, then one `done`. */
export type ChatEvent =
  | { type: 'token'; text: string }
  | { type: 'tool'; name: string }
  | { type: 'done'; reply: ChatReply }

/** Streams one answer. Errors before the stream starts (409, 422) throw ApiError; a failure midway throws too. */
export async function* chatStream(messages: ChatMessage[], signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  const res = await send('/chat/stream', { method: 'POST', body: JSON.stringify({ messages }), signal })
  if (!res.body) throw new ApiError(500, 'the server sent no stream')
  for await (const { event, data } of readSse(res.body)) {
    const payload = JSON.parse(data) as Record<string, unknown>
    if (event === 'token') yield { type: 'token', text: String(payload.text) }
    else if (event === 'tool') yield { type: 'tool', name: String(payload.name) }
    else if (event === 'done') yield { type: 'done', reply: payload as unknown as ChatReply }
    else if (event === 'error') throw new ApiError(500, String(payload.detail))
  }
}

/** "/jobs/github%3Abackend-br%2Fvagas%2312493": every special character (including "/" and "#") is encoded. */
export const jobPath = (id: string) => `/jobs/${encodeURIComponent(id)}`

function query(params: Record<string, string | number | undefined | null>): string {
  const q = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== null && value !== '') q.set(key, String(value))
  const s = q.toString()
  return s ? `?${s}` : ''
}

export const api = {
  health: () => request<Health>('/health'),
  jobs: (q: JobsQuery) => request<Page>(`/jobs${query(q)}`),
  job: (id: string) => request<Job>(jobPath(id)),
  setState: (id: string, state: JobState) =>
    request<Job>(`${jobPath(id)}/state`, { method: 'PATCH', body: JSON.stringify({ state }) }),
  prepare: (id: string) => request<Application>(`${jobPath(id)}/prepare`, { method: 'POST' }),
  cvUrl: (id: string) => `${API_URL}${jobPath(id)}/cv`,
  market: () => request<MarketStats>('/stats/market'),
  skills: () => request<SkillCount[]>('/stats/skills'),
  missingSkills: () => request<SkillCount[]>('/stats/missing-skills'),
  chat: (messages: ChatMessage[]) => request<ChatReply>('/chat', { method: 'POST', body: JSON.stringify({ messages }) }),
}
