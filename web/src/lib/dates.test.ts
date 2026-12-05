import { expect, test } from 'vitest'
import { dateTime, jobDates } from './dates'

test('a job shows the board date and when the scan found it', () => {
  const found = dateTime('2026-12-05T11:03:00Z')
  expect(found).toMatch(/2026/)
  expect(jobDates({ posted_at: '2026-11-30T00:00:00Z', first_seen: '2026-12-05T11:03:00Z' })).toBe(
    `publicada 30/11/2026 · encontrada ${found}`,
  )
})

test('without a board date only the scan time is shown', () => {
  const t = '2026-12-05T11:03:00Z'
  expect(jobDates({ posted_at: t, first_seen: t })).toBe(`encontrada ${dateTime(t)}`)
})
