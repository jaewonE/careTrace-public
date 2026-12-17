import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, Check, Circle, Loader2, Minus, X } from 'lucide-react'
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
      return <Check className={cn(c, 'text-muted-foreground')} aria-hidden />
    case 'failed':
      return <X className={cn(c, 'text-destructive')} aria-hidden />
    case 'quota':
      return <AlertTriangle className={cn(c, 'text-destructive')} aria-hidden />
    case 'skipped':
      return <Minus className={cn(c, 'text-muted-foreground/60')} aria-hidden />
    default:
      return <Circle className={cn(c, 'text-muted-foreground/40')} aria-hidden />
  }
}

/** 백엔드의 created_at은 시간대 없는 로컬 시각이다. 시간대가 없으면 로컬로 읽고, 있으면 그대로 읽는다. */
function startMs(iso: string) {
  const hasTz = /(Z|[+-]\d{2}:?\d{2})$/.test(iso)
  const t = new Date(hasTz ? iso : iso.replace(' ', 'T')).getTime()
  return Number.isNaN(t) ? Date.now() : t
}

function elapsedText(sec: number) {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return m > 0 ? `${m}분 ${s}초` : `${s}초`
}

/** 본문(main) 영역의 위치·크기를 따라가는 사각형. 사이드바는 가리지 않는다. */
function useMainRect(main: HTMLElement | null) {
  const [rect, setRect] = useState<DOMRect | null>(null)
  useEffect(() => {
    if (!main) return
    const update = () => setRect(main.getBoundingClientRect())
    update()
    const ro = new ResizeObserver(update)
    ro.observe(main)
    window.addEventListener('resize', update)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', update)
    }
  }, [main])
  return rect
}

/**
 * 작업이 대기·진행 중인 동안 본문 영역 전체를 덮는 옅은 막과 작은 진행 표시.
 * 막 아래 본문은 inert(클릭·키보드 포커스 차단)이고, 사이드바는 그대로 쓸 수 있다.
 * 부모가 작업이 대기·진행 중일 때만 그린다.
 */
export function JobOverlay({ job, title }: { job: Job; title: string }) {
  const [main] = useState(() => document.querySelector('main') as HTMLElement | null)
  const [host] = useState(() => document.createElement('div'))
  const rect = useMainRect(main)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!main) return
    host.dataset.jobOverlay = ''
    main.appendChild(host)
    const blocked: Element[] = []
    for (const el of Array.from(main.children)) {
      if (el !== host && !el.hasAttribute('inert')) {
        el.setAttribute('inert', '')
        blocked.push(el)
      }
    }
    return () => {
      for (const el of blocked) el.removeAttribute('inert')
      host.remove()
    }
  }, [main, host])

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])

  if (!main || !rect) return null

  const total = job.steps.length
  const finished = job.steps.filter((s) => s.status === 'done' || s.status === 'skipped').length
  const sec = Math.max(0, Math.floor((now - startMs(job.created_at)) / 1000))

  return createPortal(
    <div
      role="status"
      aria-live="polite"
      style={{ position: 'fixed', left: rect.left, top: rect.top, width: rect.width, height: rect.height }}
      className="z-40 flex items-center justify-center bg-background/60 px-6"
    >
      <div aria-busy="true" className="w-full max-w-sm rounded-xl border border-border bg-background p-4 shadow-sm">
        <div className="flex items-center gap-2">
          <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" aria-hidden />
          <h2 className="text-base font-medium">{title}</h2>
        </div>
        <p className="mt-1 text-xs text-muted-foreground">
          {total > 0 && `${finished}/${total} 끝 · `}경과 {elapsedText(sec)}
          {job.status === 'queued' && ' · 순서를 기다리는 중'}
        </p>
        {total > 0 && (
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-muted" aria-hidden>
            <div className="h-full bg-foreground/40 transition-all" style={{ width: `${(finished / total) * 100}%` }} />
          </div>
        )}
        <ol className="mt-3 grid max-h-64 gap-1 overflow-y-auto">
          {job.steps.map((s) => (
            <li
              key={s.name}
              aria-current={s.status === 'running' ? 'step' : undefined}
              className={cn(
                'flex flex-wrap items-center gap-x-2 py-0.5 text-[13px] text-muted-foreground',
                s.status === 'running' && 'font-medium text-foreground',
              )}
            >
              <StepIcon status={s.status} />
              <span>{s.label}</span>
              <span className="text-[11px] font-normal text-muted-foreground/60">{STATUS_TEXT[s.status]}</span>
              {s.note && <span className="text-[11px] font-normal text-muted-foreground/60">· {s.note}</span>}
            </li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-muted-foreground/70">다른 메뉴로 이동해도 작업은 계속됩니다.</p>
      </div>
    </div>,
    host,
  )
}
