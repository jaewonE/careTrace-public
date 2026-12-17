import { useCallback, useEffect, useState } from 'react'
import { api, useRefreshDoc, type Job } from '@/lib/api'

const FINAL = new Set(['done', 'failed', 'paused'])

/**
 * 작업 하나의 상태. EventSource로 job 이벤트를 받고, 끝나면(done·failed·paused) 닫고 문서 쿼리를 갱신한다.
 * 연결이 끊기면 GET /api/jobs/{id}로 한 번 확인하고, 아직 끝나지 않았으면 잠시 뒤 다시 잇는다.
 * 다시 시도(retry)한 뒤에는 setJob + reconnect를 부른다.
 */
export function useJob(jobId: number | null) {
  const [job, setJob] = useState<Job | null>(null)
  const [nonce, setNonce] = useState(0)
  const [lost, setLost] = useState(false)
  const refresh = useRefreshDoc()

  useEffect(() => {
    if (jobId === null) {
      setJob(null)
      return
    }
    let closed = false
    let timer: ReturnType<typeof setTimeout> | undefined
    setLost(false)
    const es = new EventSource(`/api/jobs/${jobId}/events`)
    const onJob = (ev: MessageEvent) => {
      let j: Job
      try {
        j = JSON.parse(ev.data)
      } catch {
        return
      }
      setJob(j)
      refresh(j.type, j.period)
      if (FINAL.has(j.status)) {
        closed = true
        es.close()
      }
    }
    es.addEventListener('job', onJob)
    es.onerror = async () => {
      if (closed) return
      closed = true
      es.close()
      try {
        const j = await api.get<Job>(`/api/jobs/${jobId}`)
        setJob(j)
        refresh(j.type, j.period)
        if (!FINAL.has(j.status)) timer = setTimeout(() => setNonce((n) => n + 1), 2000)
      } catch {
        setLost(true)
      }
    }
    return () => {
      closed = true
      es.close()
      if (timer) clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, nonce])

  const reconnect = useCallback(() => setNonce((n) => n + 1), [])
  return { job, setJob, reconnect, lost }
}
