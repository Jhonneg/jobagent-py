import { expect, test } from 'vitest'
import { readSse } from './sse'

function streamOf(...pieces: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const piece of pieces) controller.enqueue(encoder.encode(piece))
      controller.close()
    },
  })
}

test('events split across network chunks are put back together', async () => {
  const body = streamOf('event: token\ndata: {"text":"Ol', 'á"}\n\nevent: done\n', 'data: {}\n\n')
  const events = []
  for await (const e of readSse(body)) events.push(e)
  expect(events).toEqual([
    { event: 'token', data: '{"text":"Olá"}' },
    { event: 'done', data: '{}' },
  ])
})
