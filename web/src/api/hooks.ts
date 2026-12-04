/** Server data as React hooks (TanStack Query): caching, loading/error states, refetch after a change. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type JobState, type JobsQuery } from './client'

export const useHealth = () => useQuery({ queryKey: ['health'], queryFn: api.health })
export const useJobs = (q: JobsQuery) => useQuery({ queryKey: ['jobs', q], queryFn: () => api.jobs(q) })
export const useJob = (id: string) => useQuery({ queryKey: ['job', id], queryFn: () => api.job(id), enabled: !!id })
export const useMarket = () => useQuery({ queryKey: ['market'], queryFn: api.market })
export const useSkills = () => useQuery({ queryKey: ['skills'], queryFn: api.skills })
export const useMissingSkills = () => useQuery({ queryKey: ['missing'], queryFn: api.missingSkills })

export function useSetState() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, state }: { id: string; state: JobState }) => api.setState(id, state),
    onSuccess: (job) => {
      client.setQueryData(['job', job.id], job)
      return client.invalidateQueries({ queryKey: ['jobs'] }) // the job moves between Matches / Saved / Dismissed
    },
  })
}

export function usePrepare(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api.prepare(id),
    onSuccess: () => client.invalidateQueries({ queryKey: ['job', id] }),
  })
}

export const useChat = () => useMutation({ mutationFn: api.chat })
