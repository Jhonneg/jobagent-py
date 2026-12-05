import { useEffect, useRef, useState } from 'react'
import { ApiError, chatStream, type ChatMessage, type ChatReply } from '../api/client'
import Markdown from '../components/Markdown'

type Turn = ChatMessage & { reply?: ChatReply }
/** The answer being written right now: the text so far and the tools the agent has called. */
type Live = { text: string; tools: string[] }

const EXAMPLES = ['O que tem de novo para mim?', 'Qual habilidade mais me falta?', 'Quais vagas compatíveis são remotas?']

// What each tool means, for the "working" line while the agent runs.
const TOOL_LABELS: Record<string, string> = {
  search_postings: 'Buscando nas suas vagas',
  recent_matches: 'Olhando as vagas recentes',
  market_stats: 'Lendo as estatísticas do mercado',
  score_match: 'Avaliando uma vaga',
  draft_application: 'Escrevendo um rascunho de candidatura',
}

/** A conversation with the agent. History lives only in this page; nothing is stored or sent anywhere. */
export default function ChatPage() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [live, setLive] = useState<Live | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const abort = useRef<AbortController | null>(null)
  useEffect(() => () => abort.current?.abort(), []) // leaving the page stops the answer (and its cost)

  async function ask(question: string) {
    const q = question.trim()
    if (!q || live) return
    const history: Turn[] = [...turns, { role: 'user', content: q }]
    setTurns(history)
    setText('')
    setError(null)
    setLive({ text: '', tools: [] })
    abort.current = new AbortController()
    try {
      const messages = history.slice(-20).map(({ role, content }) => ({ role, content })) // the API takes up to 20
      for await (const event of chatStream(messages, abort.current.signal)) {
        if (event.type === 'token') setLive((l) => l && { ...l, text: l.text + event.text })
        else if (event.type === 'tool') setLive((l) => l && { text: '', tools: [...l.tools, event.name] }) // text before a tool call was only thinking aloud
        else setTurns([...history, { role: 'assistant', content: event.reply.answer, reply: event.reply }]) // the final answer wins
      }
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) setError(e instanceof Error ? e : new Error(String(e)))
    } finally {
      setLive(null)
    }
  }

  const cost = turns.reduce((sum, t) => sum + (t.reply?.cost_usd ?? 0), 0)
  const noAgent = error instanceof ApiError && error.status === 409
  const lastTool = live?.tools.at(-1)

  return (
    <section className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Pergunte sobre as suas vagas</h1>
      <p className="text-sm opacity-70">
        O agente pode buscar, ler estatísticas, avaliar uma vaga e salvar um rascunho. Ele nunca envia nem se candidata. Custo da sessão: ~US$
        {cost.toFixed(4)}
      </p>
      <div className="flex flex-col gap-2">
        {turns.map((t, i) => (
          <div key={i} className={`chat ${t.role === 'user' ? 'chat-end' : 'chat-start'}`}>
            {t.role === 'user' ? (
              <div className="chat-bubble chat-bubble-primary whitespace-pre-wrap">{t.content}</div>
            ) : (
              <div className="chat-bubble"><Markdown text={t.content} /></div>
            )}
            {t.reply && (
              <div className="chat-footer text-xs opacity-60">
                ferramentas: {t.reply.tool_calls.map((c) => String(c.name)).join(', ') || 'nenhuma'} · ~US${t.reply.cost_usd.toFixed(4)}
                {t.reply.stopped_by_limit && ' · parou no limite de passos'}
              </div>
            )}
          </div>
        ))}
        {live && (
          <div className="chat chat-start" aria-live="polite">
            <div className="chat-bubble">
              {live.text ? <Markdown text={live.text} /> : <span className="loading loading-dots" aria-label="pensando" />}
            </div>
            {lastTool && !live.text && <div className="chat-footer text-xs opacity-60">{TOOL_LABELS[lastTool] ?? lastTool}…</div>}
          </div>
        )}
      </div>
      {noAgent && <div className="alert alert-warning">O agente precisa da OPENAI_API_KEY no .env (depois reinicie o `jobagent serve`).</div>}
      {error && !noAgent && <div className="alert alert-error">{error.message}</div>}
      {turns.length === 0 && (
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" className="btn btn-sm btn-outline" onClick={() => void ask(e)}>{e}</button>
          ))}
        </div>
      )}
      <form className="join w-full" onSubmit={(e) => (e.preventDefault(), void ask(text))}>
        <input className="input join-item flex-1" placeholder="Faça uma pergunta…" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} />
        {live ? (
          <button type="button" className="btn join-item" onClick={() => abort.current?.abort()}>Parar</button>
        ) : (
          <button type="submit" className="btn btn-primary join-item" disabled={!text.trim()}>Enviar</button>
        )}
      </form>
    </section>
  )
}
