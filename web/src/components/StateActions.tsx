import type { JobState } from '../api/client'
import { useSetState } from '../api/hooks'

/** Save / Dismiss / Restore buttons. "Applied" is not a state (he decided): he tracks that himself. */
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
      {state !== 'saved' && button('saved', 'Save', 'btn-primary')}
      {state !== 'dismissed' && button('dismissed', 'Dismiss', 'btn-ghost')}
      {state !== 'new' && button('new', 'Restore', 'btn-outline')}
    </div>
  )
}
