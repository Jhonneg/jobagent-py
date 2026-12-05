import { useSearchParams } from 'react-router'
import { api } from '../api/client'
import { useJob, usePrepare } from '../api/hooks'
import KeywordReport from '../components/KeywordReport'
import StateActions from '../components/StateActions'
import { safeUrl } from '../lib/safeUrl'
import { jobDates } from '../lib/dates'

/** One job: what was extracted, why it passed or failed, and the application draft to review ("approval queue"). */
export default function JobPage() {
  const [params] = useSearchParams()
  const id = params.get('id') ?? ''
  const job = useJob(id)
  const prepare = usePrepare(id)

  if (job.isPending) return <span className="loading loading-dots" />
  if (job.isError) return <div className="alert alert-error">Could not load this job: {job.error.message}</div>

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
            {[ex?.company ?? j.company, ex?.mode, ex?.city, ex?.seniority, jobDates(j)].filter(Boolean).join(' · ')}
          </p>
          {url && (
            <a href={url} target="_blank" rel="noreferrer noopener" className="link link-primary w-fit">
              Open the posting
            </a>
          )}
          <div className="stats stats-horizontal bg-base-200 w-fit">
            <div className="stat py-2">
              <div className="stat-title">Score</div>
              <div className="stat-value text-2xl">{j.verdict.score}</div>
            </div>
            <div className="stat py-2">
              <div className="stat-title">Verdict</div>
              <div className={`stat-value text-2xl ${j.verdict.status === 'pass' ? 'text-success' : 'text-error'}`}>{j.verdict.status}</div>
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
            <h2 className="card-title mr-auto">Application draft</h2>
            <button type="button" className="btn btn-primary btn-sm" disabled={prepare.isPending} onClick={() => prepare.mutate()}>
              {prepare.isPending ? 'Preparing…' : app ? 'Prepare again' : 'Prepare application'}
            </button>
          </div>
          {prepare.isError && <div className="alert alert-error">{prepare.error.message}</div>}
          {!app && <p className="opacity-70">No draft yet. Preparing picks true facts from your profile; nothing is sent.</p>}
          {app && (
            <>
              {app.warnings.length > 0 ? (
                <div role="alert" className="alert alert-warning flex-col items-start">
                  <strong>Check before sending:</strong>
                  <ul className="list-disc pl-5">{app.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                </div>
              ) : (
                <div className="alert alert-success">The claim check found nothing your profile does not support.</div>
              )}
              <KeywordReport keywords={app.selection.keywords} />
              <pre className="whitespace-pre-wrap rounded-box bg-base-200 p-4 font-sans">{app.cover}</pre>
              <p className="text-xs opacity-60">
                {app.used_llm ? 'Written by the LLM from your facts' : 'Template note (no LLM)'} · {app.lang} · {new Date(app.generated_at).toLocaleString()}
              </p>
              <h3 className="font-semibold">CV preview</h3>
              {/* sandbox with no permissions: the CV page cannot run scripts or navigate this page */}
              <iframe title="CV preview" src={api.cvUrl(j.id)} sandbox="" className="h-[80vh] w-full rounded-box bg-white" />
              <a href={api.cvUrl(j.id)} target="_blank" rel="noreferrer noopener" className="link text-sm w-fit">
                Open the CV in a tab (Ctrl+P to save as PDF)
              </a>
            </>
          )}
        </div>
      </div>
    </article>
  )
}
