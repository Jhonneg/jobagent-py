import { expect, test } from 'vitest'
import { safeUrl } from './safeUrl'

test('only https links survive', () => {
  expect(safeUrl('https://jobs.lever.co/x/1')).toBe('https://jobs.lever.co/x/1')
  expect(safeUrl('javascript:alert(1)')).toBeUndefined()
  expect(safeUrl('http://insecure.example')).toBeUndefined()
  expect(safeUrl(null)).toBeUndefined()
})
