import type { JobState } from '../api/client'
import { useSetState } from '../api/hooks'

/** Save / Dismiss / Restore buttons (Salvar / Descartar / Restaurar). "Applied" is not a state (he decided): he tracks that himself. */
export default function StateActions({ id, state }: { id: string; state: JobState }) {
  const setState = useSetState()
  const button = (to: JobState, label: string, style: string) => (
    <button
      type="button"
      className={`btn btn-xs ${style}`}
      disabled={setState.isPending}
      onClick={() => setState.mutate({ id, state: to })}
    >
      {label}
    </button>
  )
  return (
    <div className="flex gap-1">
      {state !== 'saved' && button('saved', 'Salvar', 'btn-primary')}
      {state !== 'dismissed' && button('dismissed', 'Descartar', 'btn-ghost')}
      {state !== 'new' && button('new', 'Restaurar', 'btn-outline')}
    </div>
  )
}
