import { useState } from 'react'
import { ApiError, type ChatMessage, type ChatReply } from '../api/client'
import { useChat } from '../api/hooks'

type Turn = ChatMessage & { reply?: ChatReply }

const EXAMPLES = ["What's new that fits me?", 'Which skill am I missing most?', 'Which matches are remote?']

/** A conversation with the agent. History lives only in this page; nothing is stored or sent anywhere. */
export default function ChatPage() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const chat = useChat()

  function ask(question: string) {
    const q = question.trim()
    if (!q || chat.isPending) return
    const history: Turn[] = [...turns, { role: 'user', content: q }]
    setTurns(history)
    setText('')
    chat.mutate(
      history.slice(-20).map(({ role, content }) => ({ role, content })), // the API accepts up to 20 messages
      { onSuccess: (reply) => setTurns([...history, { role: 'assistant', content: reply.answer, reply }]) },
    )
  }

  const cost = turns.reduce((sum, t) => sum + (t.reply?.cost_usd ?? 0), 0)
  const noAgent = chat.error instanceof ApiError && chat.error.status === 409

  return (
    <section className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Ask about your jobs</h1>
      <p className="text-sm opacity-70">
        The agent can search, read stats, score a job and save a draft. It can never send or apply. Session cost: ~US$
        {cost.toFixed(4)}
      </p>
      <div className="flex flex-col gap-2">
        {turns.map((t, i) => (
          <div key={i} className={`chat ${t.role === 'user' ? 'chat-end' : 'chat-start'}`}>
            <div className={`chat-bubble whitespace-pre-wrap ${t.role === 'user' ? 'chat-bubble-primary' : ''}`}>{t.content}</div>
            {t.reply && (
              <div className="chat-footer text-xs opacity-60">
                tools: {t.reply.tool_calls.map((c) => String(c.name)).join(', ') || 'none'} · ~US${t.reply.cost_usd.toFixed(4)}
                {t.reply.stopped_by_limit && ' · stopped by the step limit'}
              </div>
            )}
          </div>
        ))}
        {chat.isPending && <span className="loading loading-dots" />}
      </div>
      {noAgent && <div className="alert alert-warning">The agent needs OPENAI_API_KEY in .env (then restart `jobagent serve`).</div>}
      {chat.isError && !noAgent && <div className="alert alert-error">{chat.error.message}</div>}
      {turns.length === 0 && (
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" className="btn btn-sm btn-outline" onClick={() => ask(e)}>{e}</button>
          ))}
        </div>
      )}
      <form className="join w-full" onSubmit={(e) => (e.preventDefault(), ask(text))}>
        <input className="input join-item flex-1" placeholder="Ask a question…" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} />
        <button type="submit" className="btn btn-primary join-item" disabled={chat.isPending || !text.trim()}>Send</button>
      </form>
    </section>
  )
}
