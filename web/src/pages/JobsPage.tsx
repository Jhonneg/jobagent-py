import { useState } from 'react'
import type { JobsQuery } from '../api/client'
import { useJobs } from '../api/hooks'
import JobList from '../components/JobList'

const PAGE = 25

type Props = { title: string; query: JobsQuery; empty: string; showReasons?: boolean }

/** One page component for Matches, Rejected, Saved and Dismissed: only the fixed query differs. */
export default function JobsPage({ title, query, empty, showReasons = false }: Props) {
  const [mode, setMode] = useState<JobsQuery['mode']>(undefined)
  const [minScore, setMinScore] = useState(0)
  const [text, setText] = useState('')
  const [sort, setSort] = useState<NonNullable<JobsQuery['sort']>>('score')
  const [offset, setOffset] = useState(0)
  const jobs = useJobs({ ...query, mode, min_score: minScore, q: text || undefined, sort, limit: PAGE, offset })
  const total = jobs.data?.total ?? 0

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <h1 className="text-2xl font-bold mr-auto">
          {title} {jobs.data && <span className="badge badge-neutral align-middle">{total}</span>}
        </h1>
        <input
          className="input input-sm w-48"
          placeholder="Buscar cargo ou empresa"
          value={text}
          onChange={(e) => (setText(e.target.value), setOffset(0))}
        />
        <select
          className="select select-sm w-36"
          aria-label="Ordenar"
          value={sort}
          onChange={(e) => (setSort(e.target.value as NonNullable<JobsQuery['sort']>), setOffset(0))}
        >
          <option value="score">Mais compatíveis</option>
          <option value="date">Mais recentes</option>
        </select>
        <select
          className="select select-sm w-36"
          aria-label="Modelo de trabalho"
          value={mode ?? ''}
          onChange={(e) => (setMode((e.target.value || undefined) as JobsQuery['mode']), setOffset(0))}
        >
          <option value="">Qualquer modelo</option>
          <option value="remote">Remoto</option>
          <option value="hybrid">Híbrido</option>
          <option value="onsite">Presencial</option>
        </select>
        <label className="flex items-center gap-2 text-sm">
          Nota mínima
          <input
            type="number"
            min={0}
            max={100}
            step={10}
            className="input input-sm w-20"
            value={minScore}
            onChange={(e) => (setMinScore(Number(e.target.value)), setOffset(0))}
          />
        </label>
      </div>

      {jobs.isPending && <span className="loading loading-dots" />}
      {jobs.isError && <div className="alert alert-error">Não foi possível carregar as vagas: {jobs.error.message}</div>}
      {jobs.data && jobs.data.items.length === 0 && <p className="opacity-70">{empty}</p>}
      {jobs.data && <JobList jobs={jobs.data.items} showReasons={showReasons} />}

      {total > PAGE && (
        <div className="join mt-4">
          <button type="button" className="join-item btn btn-sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
            Anterior
          </button>
          <span className="join-item btn btn-sm btn-disabled">
            {offset + 1}-{Math.min(offset + PAGE, total)} de {total}
          </span>
          <button type="button" className="join-item btn btn-sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
            Próxima
          </button>
        </div>
      )}
    </section>
  )
}
