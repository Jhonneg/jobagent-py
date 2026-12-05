import { Link } from 'react-router'
import type { JobSummary } from '../api/client'
import { jobDates } from '../lib/dates'
import { modeLabel } from '../lib/labels'
import { safeUrl } from '../lib/safeUrl'
import StateActions from './StateActions'

function ScoreBadge({ score }: { score: number }) {
  const style = score >= 60 ? 'badge-success' : score >= 40 ? 'badge-warning' : 'badge-ghost'
  return <span className={`badge ${style} font-mono`}>{score}</span>
}

/** Job text is rendered as plain text (React escapes it); links only when they are https. */
export default function JobList({ jobs, showReasons = false }: { jobs: JobSummary[]; showReasons?: boolean }) {
  return (
    <ul className="flex flex-col gap-2">
      {jobs.map((job) => {
        const url = safeUrl(job.url)
        const notes = showReasons ? job.reasons : job.flags
        return (
          <li key={job.id} className="card card-sm bg-base-100 shadow-sm">
            <div className="card-body flex-row items-start gap-3">
              <ScoreBadge score={job.score} />
              <div className="flex-1 min-w-0">
                <Link to={`/job?id=${encodeURIComponent(job.id)}`} className="link link-hover font-semibold">
                  {job.title}
                </Link>
                <div className="text-sm opacity-70">
                  {[job.company, job.mode && modeLabel(job.mode), job.city, jobDates(job)].filter(Boolean).join(' · ')}
                  {url && (
                    <>
                      {' · '}
                      <a href={url} target="_blank" rel="noreferrer noopener" className="link">
                        vaga
                      </a>
                    </>
                  )}
                </div>
                {notes.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {notes.map((n) => (
                      <span key={n} className={`badge badge-sm ${showReasons ? 'badge-error badge-outline' : 'badge-outline'}`}>
                        {n}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <StateActions id={job.id} state={job.state} />
            </div>
          </li>
        )
      })}
    </ul>
  )
}
