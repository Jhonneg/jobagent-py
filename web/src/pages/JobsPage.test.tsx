import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { mockApi, page, renderPage, summary } from '../test/utils'
import JobsPage from './JobsPage'

test('matches show flags, link only https postings, and a dismissed job leaves the list', async () => {
  let dismissed = false
  const good = summary()
  const evil = summary({ id: 'evil#2', title: '<b>Evil</b> job', url: 'javascript:alert(1)', flags: ['commute ~75 min: borderline'] })
  const calls = mockApi({
    'GET /jobs': () => page(dismissed ? [evil] : [good, evil]),
    [`PATCH /jobs/${good.id}/state`]: () => ((dismissed = true), { ...good, state: 'dismissed' }),
  })
  renderPage(<JobsPage title="Matches" query={{ status: 'pass', state: 'new' }} empty="none" />)

  const first = (await screen.findByText(good.title)).closest('li')!
  expect(within(first).getByText('remote')).toBeInTheDocument()
  expect(within(first).getByText(/posted 2026-11-30 · found \d+ Dec 2026, \d\d:\d\d/)).toBeInTheDocument() // the scan time
  expect(within(first).getByRole('link', { name: 'posting' })).toHaveAttribute('href', good.url)

  const second = screen.getByText('<b>Evil</b> job').closest('li')! // rendered as text, not HTML
  expect(within(second).queryByRole('link', { name: 'posting' })).toBeNull() // javascript: never becomes a link
  expect(within(second).getByText('commute ~75 min: borderline')).toBeInTheDocument()

  await userEvent.click(within(first).getByRole('button', { name: 'Dismiss' }))
  await waitFor(() => expect(screen.queryByText(good.title)).toBeNull())
  expect(calls).toContainEqual({ method: 'PATCH', path: `/jobs/${good.id}/state`, query: '', body: { state: 'dismissed' } })
  expect(calls[0].path).toBe('/jobs')
})

test('rejected jobs show their reasons', async () => {
  mockApi({ 'GET /jobs': () => page([summary({ status: 'reject', score: 0, reasons: ['seniority: senior'], flags: [] })]) })
  renderPage(<JobsPage title="Rejected" query={{ status: 'reject' }} empty="none" showReasons />)
  expect(await screen.findByText('seniority: senior')).toBeInTheDocument()
})

test('filters go to the API as query parameters', async () => {
  const calls = mockApi({ 'GET /jobs': () => page([]) })
  renderPage(<JobsPage title="Matches" query={{ status: 'pass' }} empty="Nothing here" />)
  await screen.findByText('Nothing here')
  await userEvent.selectOptions(screen.getByLabelText('Work mode'), 'remote')
  await waitFor(() => expect(calls.length).toBeGreaterThan(1))
  const last = new URLSearchParams(calls.at(-1)!.query)
  expect([last.get('mode'), last.get('status')]).toEqual(['remote', 'pass'])
  expect(new URLSearchParams(calls[0].query).get('mode')).toBeNull() // no filter before the change
})

test('sorting by date asks the API for the newest first and starts again at page one', async () => {
  const calls = mockApi({ 'GET /jobs': () => page([summary()]) })
  renderPage(<JobsPage title="Matches" query={{ status: 'pass' }} empty="none" />)
  await screen.findByText(summary().title)
  expect(new URLSearchParams(calls[0].query).get('sort')).toBe('score') // best match is the default

  await userEvent.selectOptions(screen.getByLabelText('Sort'), 'date')
  await waitFor(() => expect(new URLSearchParams(calls.at(-1)!.query).get('sort')).toBe('date'))
  expect(new URLSearchParams(calls.at(-1)!.query).get('offset')).toBe('0')
})
