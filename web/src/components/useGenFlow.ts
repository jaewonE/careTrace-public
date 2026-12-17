import { useEffect, useState } from 'react'
import { useJob } from '@/components/useJob'
import { ApiError, useActiveJobs, useRetryJob } from '@/lib/api'

const ACTIVE = new Set(['queued', 'running'])

/**
 * 작성 단추 하나의 흐름: 시작 → 409(고친 글 있음이면 확인, 진행 중이면 붙기) → 진행 보기.
 * 화면을 열 때 이미 진행 중인 작업이 있으면 붙는다.
 */
export function useGenFlow(
  type: string,
  period: string,
  post: (overwrite: boolean) => Promise<{ job_id: number }>,
  before?: () => Promise<unknown>,
) {
  const active = useActiveJobs(type, period)
  const retry = useRetryJob()
  const [jobId, setJobId] = useState<number | null>(null)
  const { job, setJob, reconnect, lost } = useJob(jobId)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState<string[] | null>(null)
  const [pending, setPending] = useState(false)

  useEffect(() => {
    if (jobId === null && active.data && active.data.length > 0) setJobId(active.data[0].id)
  }, [active.data, jobId])

  const running = !!job && ACTIVE.has(job.status)

  async function start(overwrite = false) {
    setError('')
    setPending(true)
    try {
      if (before) await before()
      const r = await post(overwrite)
      setConfirm(null)
      setJob(null)
      setJobId(r.job_id)
      reconnect()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        if (Array.isArray(e.body.edited)) {
          setConfirm(e.body.edited.map(String))
          return
        }
        if (typeof e.body.job_id === 'number') {
          setConfirm(null)
          setJobId(e.body.job_id)
          reconnect()
          return
        }
      }
      setConfirm(null)
      setError(e instanceof Error ? e.message : '작성을 시작하지 못했습니다')
    } finally {
      setPending(false)
    }
  }

  const progress = job
    ? {
        job,
        retrying: retry.isPending,
        retryError: retry.error?.message,
        onRetry: () =>
          retry.mutate(job.id, {
            onSuccess: (j) => {
              setJob(j)
              reconnect()
            },
          }),
        onDismiss: () => setJobId(null),
      }
    : null

  return {
    start,
    running,
    busy: running || pending,
    error,
    lost: lost && !job,
    confirm,
    closeConfirm: () => setConfirm(null),
    progress,
  }
}
