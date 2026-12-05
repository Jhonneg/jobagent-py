/**
 * Reads Server-Sent Events from a fetch response body. The browser's own EventSource only does GET
 * requests, and /chat/stream needs a POST with the conversation in the body, so we read the stream by hand.
 *
 * The format: events are separated by a blank line; each has an `event: name` and a `data: ...` line.
 */
export type SseEvent = { event: string; data: string }

export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder() // stream: true below keeps a multi-byte letter (é, ã) split across chunks intact
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    // A network chunk can end in the middle of an event: only parse complete ones, keep the rest.
    let end: number
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const parsed = parseBlock(block)
      if (parsed) yield parsed
    }
  }
  const last = parseBlock(buffer)
  if (last) yield last
}

export function parseBlock(block: string): SseEvent | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
  }
  return data.length ? { event, data: data.join('\n') } : null
}
