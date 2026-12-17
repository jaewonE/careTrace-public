import { AlertTriangle, Check, Circle, Loader2, Minus, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { UNRESOLVED_ANCHOR } from '@/components/NameFixBox'
import { jumpTo } from '@/components/useAnchorScroll'
import { dateTime } from '@/lib/date'
import type { Job, JobStep } from '@/lib/api'
import { cn } from '@/lib/utils'

const STATUS_TEXT: Record<JobStep['status'], string> = {
  pending: '대기',
  running: '진행 중',
  done: '끝',
  skipped: '건너뜀',
  failed: '실패',
  quota: '한도 초과',
}

function StepIcon({ status }: { status: JobStep['status'] }) {
  const c = 'size-4 shrink-0'
  switch (status) {
    case 'running':
      return <Loader2 className={cn(c, 'animate-spin text-foreground')} aria-hidden />
    case 'done':
      return <Check className={cn(c, 'text-success')} aria-hidden />
    case 'failed':
      return <X className={cn(c, 'text-destructive')} aria-hidden />
    case 'quota':
      return <AlertTriangle className={cn(c, 'text-destructive')} aria-hidden />
    case 'skipped':
      return <Minus className={cn(c, 'text-muted-foreground')} aria-hidden />
    default:
      return <Circle className={cn(c, 'text-muted-foreground/60')} aria-hidden />
  }
}

const WINDOW_TEXT = { '5h': '5시간', weekly: '주간' } as const

/** 작업의 단계 목록과 멈춤·실패 안내 */
export function JobProgress({
  job,
  onRetry,
  retrying,
  retryError,
  onDismiss,
}: {
  job: Job
  onRetry: () => void
  retrying?: boolean
  retryError?: string
  onDismiss?: () => void
}) {
  const navigate = useNavigate()
  const quota = job.steps.find((s) => s.status === 'quota')
  const failedStep = job.steps.find((s) => s.status === 'failed')
  const finished = job.status === 'done'

  return (
    <section aria-label="작업 진행" className="rounded-lg border border-border p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">
          {finished ? '작업이 끝났습니다' : job.status === 'paused' ? '작업이 멈췄습니다' : job.status === 'failed' ? '작업에 실패했습니다' : '작업하는 중'}
        </h3>
        {onDismiss && (finished || job.status === 'failed') && (
          <Button size="sm" variant="ghost" onClick={onDismiss}>
            닫기
          </Button>
        )}
      </div>
      <ol className="mt-2.5 grid gap-1.5">
        {job.steps.map((s) => (
          <li key={s.name} className="flex flex-wrap items-center gap-x-2 text-sm">
            <StepIcon status={s.status} />
            <span className={cn(s.status === 'pending' && 'text-muted-foreground')}>{s.label}</span>
            <span className="text-xs text-muted-foreground">{STATUS_TEXT[s.status]}</span>
            {s.note && <span className="text-xs text-muted-foreground">· {s.note}</span>}
            {s.note?.includes('이름 확인') && job.type === 'notice' && (
              <button
                type="button"
                className="text-xs underline"
                onClick={() => {
                  if (!jumpTo(UNRESOLVED_ANCHOR)) navigate(`/notice/${job.period}#${encodeURIComponent(UNRESOLVED_ANCHOR)}`)
                }}
              >
                확인하러 가기
              </button>
            )}
          </li>
        ))}
      </ol>

      {job.status === 'paused' && (
        <div className="mt-3 text-sm" role="status">
          <p>
            사용 한도를 넘었습니다.{' '}
            {quota?.reset_at
              ? `${dateTime(quota.reset_at, true)}에 다시 쓸 수 있어요${quota.window ? ` (${WINDOW_TEXT[quota.window]} 한도)` : ''}.`
              : '언제 풀리는지 알 수 없습니다.'}
          </p>
          <Button size="sm" className="mt-2" onClick={onRetry} disabled={retrying}>
            다시 시도
          </Button>
        </div>
      )}
      {job.status === 'failed' && (
        <div className="mt-3 text-sm" role="alert">
          <p className="text-destructive">{failedStep?.error ?? '작업이 실패했습니다.'}</p>
          <Button size="sm" className="mt-2" onClick={onRetry} disabled={retrying}>
            다시 시도
          </Button>
        </div>
      )}
      {retryError && <p className="mt-2 text-sm text-destructive">{retryError}</p>}
    </section>
  )
}
