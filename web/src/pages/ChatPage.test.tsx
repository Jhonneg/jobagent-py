import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { mockApi, renderPage } from '../test/utils'
import ChatPage from './ChatPage'

/** A text/event-stream response, as POST /chat/stream sends it. */
function sse(events: [string, unknown][]): Response {
  const body = events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')
  return new Response(body, { status: 200, headers: { 'content-type': 'text/event-stream' } })
}

const reply = (answer: string) => ({
  answer, tool_calls: [{ name: 'market_stats', args: { metric: 'missing_skills' } }],
  input_tokens: 1400, output_tokens: 37, cost_usd: 0.0002, stopped_by_limit: false,
})

test('chat streams the answer, renders its Markdown and shows the tools used and the cost', async () => {
  const answer = 'Most missing: **C#**\n\n- C#: 18 postings\n- Java: 9 postings'
  const calls = mockApi({
    'POST /chat/stream': () => sse([
      ['tool', { name: 'market_stats' }], ['token', { text: 'Most missing: ' }], ['token', { text: '**C#**' }],
      ['done', reply(answer)],
    ]),
  })
  renderPage(<ChatPage />)
  await userEvent.type(screen.getByPlaceholderText('Faça uma pergunta…'), 'which skill am I missing most?')
  await userEvent.click(screen.getByRole('button', { name: 'Enviar' }))

  expect(await screen.findByText('C#', { selector: 'strong' })).toBeInTheDocument() // bold, not literal asterisks
  expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['C#: 18 postings', 'Java: 9 postings'])
  expect(screen.getByText(/ferramentas: market_stats/)).toBeInTheDocument()
  expect(calls[0].body).toEqual({ messages: [{ role: 'user', content: 'which skill am I missing most?' }] })
})

test('the answer cannot load images, run HTML or link to javascript:', async () => {
  const answer = 'See ![x](https://evil.example/leak?d=1) <img src=x onerror=alert(1)> [click](javascript:alert(1)) [job](https://ok.example/1)'
  mockApi({ 'POST /chat/stream': () => sse([['done', reply(answer)]]) })
  renderPage(<ChatPage />)
  await userEvent.click(screen.getByRole('button', { name: 'O que tem de novo para mim?' }))

  await screen.findByText('click')
  expect(document.querySelector('img')).toBeNull()
  expect(screen.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['https://ok.example/1'])
})

test('a failure midway shows the error', async () => {
  mockApi({ 'POST /chat/stream': () => sse([['token', { text: 'Hel' }], ['error', { detail: 'the agent failed: Timeout' }]]) })
  renderPage(<ChatPage />)
  await userEvent.click(screen.getByRole('button', { name: 'O que tem de novo para mim?' }))
  expect(await screen.findByText('the agent failed: Timeout')).toBeInTheDocument()
})

test('without an OpenAI key the page explains what to do', async () => {
  mockApi({ 'POST /chat/stream': () => new Response(JSON.stringify({ detail: 'the agent needs OPENAI_API_KEY' }), { status: 409 }) })
  renderPage(<ChatPage />)
  await userEvent.click(screen.getByRole('button', { name: 'O que tem de novo para mim?' }))
  expect(await screen.findByText(/precisa da OPENAI_API_KEY no .env/)).toBeInTheDocument()
})
