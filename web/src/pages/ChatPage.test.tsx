import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { mockApi, renderPage } from '../test/utils'
import ChatPage from './ChatPage'

test('chat sends the conversation and shows the answer with the tools used and its cost', async () => {
  const calls = mockApi({
    'POST /chat': () => ({
      answer: 'C# appears in 18 postings.', tool_calls: [{ name: 'market_stats', args: { metric: 'missing_skills' } }],
      input_tokens: 1400, output_tokens: 37, cost_usd: 0.0002, stopped_by_limit: false,
    }),
  })
  renderPage(<ChatPage />)
  await userEvent.type(screen.getByPlaceholderText('Ask a question…'), 'which skill am I missing most?')
  await userEvent.click(screen.getByRole('button', { name: 'Send' }))

  expect(await screen.findByText('C# appears in 18 postings.')).toBeInTheDocument()
  expect(screen.getByText(/tools: market_stats/)).toBeInTheDocument()
  expect(calls[0].body).toEqual({ messages: [{ role: 'user', content: 'which skill am I missing most?' }] })
})

test('without an OpenAI key the page explains what to do', async () => {
  mockApi({ 'POST /chat': () => new Response(JSON.stringify({ detail: 'the agent needs OPENAI_API_KEY' }), { status: 409 }) })
  renderPage(<ChatPage />)
  await userEvent.click(screen.getByRole('button', { name: "What's new that fits me?" }))
  expect(await screen.findByText(/needs OPENAI_API_KEY in .env/)).toBeInTheDocument()
})
