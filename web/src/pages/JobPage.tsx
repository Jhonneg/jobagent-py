import { useSearchParams } from 'react-router'
import { api } from '../api/client'
import { useJob, usePrepare } from '../api/hooks'
import KeywordReport from '../components/KeywordReport'
import StateActions from '../components/StateActions'
import { safeUrl } from '../lib/safeUrl'
import { dateTime, jobDates } from '../lib/dates'
import { modeLabel, seniorityLabel, statusLabel } from '../lib/labels'

/** One job: what was extracted, why it passed or failed, and the application draft to review ("approval queue"). */
export default function JobPage() {
  const [params] = useSearchParams()
  const id = params.get('id') ?? ''
  const job = useJob(id)
  const prepare = usePrepare(id)

  if (job.isPending) return <span className="loading loading-dots" />
  if (job.isError) return <div className="alert alert-error">Não foi possível carregar esta vaga: {job.error.message}</div>

  const j = job.data
  const ex = j.extracted
  const app = prepare.data ?? j.application
  const url = safeUrl(j.url)

  return (
    <article className="flex flex-col gap-4">
      <div className="card bg-base-100 shadow-sm">
        <div className="card-body">
          <div className="flex flex-wrap items-start gap-2">
            <h1 className="card-title text-2xl mr-auto">{j.title}</h1>
            <StateActions id={j.id} state={j.state} />
          </div>
          <p className="opacity-70">
            {[ex?.company ?? j.company, ex && modeLabel(ex.mode), ex?.city, ex && seniorityLabel(ex.seniority), jobDates(j)].filter(Boolean).join(' · ')}
          </p>
          {url && (
            <a href={url} target="_blank" rel="noreferrer noopener" className="link link-primary w-fit">
              Abrir a vaga
            </a>
          )}
          <div className="stats stats-horizontal bg-base-200 w-fit">
            <div className="stat py-2">
              <div className="stat-title">Nota</div>
              <div className="stat-value text-2xl">{j.verdict.score}</div>
            </div>
            <div className="stat py-2">
              <div className="stat-title">Resultado</div>
              <div className={`stat-value text-2xl ${j.verdict.status === 'pass' ? 'text-success' : 'text-error'}`}>{statusLabel(j.verdict.status)}</div>
            </div>
          </div>
          {[...j.verdict.reasons, ...j.verdict.flags].length > 0 && (
            <ul className="list-disc pl-5 text-sm">
              {j.verdict.reasons.map((r) => <li key={r} className="text-error">{r}</li>)}
              {j.verdict.flags.map((f) => <li key={f}>{f}</li>)}
            </ul>
          )}
          {ex && ex.stack.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {ex.stack.map((s) => (
                <span key={s} className={`badge ${j.verdict.overlap.includes(s) ? 'badge-success' : 'badge-outline'}`}>{s}</span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="card bg-base-100 shadow-sm">
        <div className="card-body">
          <div className="flex items-center gap-2">
            <h2 className="card-title mr-auto">Rascunho da candidatura</h2>
            <button type="button" className="btn btn-primary btn-sm" disabled={prepare.isPending} onClick={() => prepare.mutate()}>
              {prepare.isPending ? 'Preparando…' : app ? 'Preparar de novo' : 'Preparar candidatura'}
            </button>
          </div>
          {prepare.isError && <div className="alert alert-error">{prepare.error.message}</div>}
          {!app && <p className="opacity-70">Ainda sem rascunho. Preparar escolhe fatos verdadeiros do seu perfil; nada é enviado.</p>}
          {app && (
            <>
              {app.warnings.length > 0 ? (
                <div role="alert" className="alert alert-warning flex-col items-start">
                  <strong>Confira antes de enviar:</strong>
                  <ul className="list-disc pl-5">{app.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                </div>
              ) : (
                <div className="alert alert-success">A checagem não encontrou nada que o seu perfil não comprove.</div>
              )}
              <KeywordReport keywords={app.selection.keywords} />
              <pre className="whitespace-pre-wrap rounded-box bg-base-200 p-4 font-sans">{app.cover}</pre>
              <p className="text-xs opacity-60">
                {app.used_llm ? 'Escrita pelo LLM a partir dos seus dados' : 'Carta modelo (sem LLM)'} · {app.lang} · {dateTime(app.generated_at)}
              </p>
              <h3 className="font-semibold">Prévia do currículo</h3>
              {/* sandbox with no permissions: the CV page cannot run scripts or navigate this page */}
              <iframe title="Prévia do currículo" src={api.cvUrl(j.id)} sandbox="" className="h-[80vh] w-full rounded-box bg-white" />
              <a href={api.cvUrl(j.id)} target="_blank" rel="noreferrer noopener" className="link text-sm w-fit">
                Abrir o currículo numa aba (Ctrl+P para salvar em PDF)
              </a>
            </>
          )}
        </div>
      </div>
    </article>
  )
}
