import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export type MarkKind = 'input' | 'notice' | 'journal' | 'observation'

const MARK: Record<MarkKind, string> = {
  input: 'border border-kind-input',
  notice: 'rounded-xs bg-kind-notice',
  journal: 'rounded-xs bg-kind-journal',
  observation: 'rounded-xs bg-kind-observation',
}

/** 8px 사각 표시. 빈 사각형=교사 입력, 채운 사각형=결과물 종류. */
export function Mark({ kind, className }: { kind: MarkKind; className?: string }) {
  return <span aria-hidden className={cn('size-2 shrink-0', MARK[kind], className)} />
}

/**
 * 이름표 줄: 왼쪽 96px 거터(표시·이름·보조 설명) + 24px 간격 + 내용.
 * - `full`: 거터 없이 전체 폭(관찰 첫 구획).
 * - `noTop`: 윗선·윗 여백 없이 앞 줄에 붙는다(전체 폭 줄 바로 다음 줄). 기본 위 padding 32px 대신 8px.
 * - `last`: 아랫선도 긋는다.
 * - `headFirst`: 내용 첫 요소가 32px 항목 머리일 때 거터 제목과 첫 글줄을 맞춘다.
 */
export function Row({
  id,
  kind,
  name,
  hint,
  full,
  noTop,
  last,
  headFirst,
  className,
  children,
}: {
  id?: string
  kind?: MarkKind
  name?: ReactNode
  hint?: ReactNode
  full?: boolean
  noTop?: boolean
  last?: boolean
  headFirst?: boolean
  className?: string
  children: ReactNode
}) {
  const edge = cn(noTop ? 'border-t-0 pt-2' : 'border-t border-border pt-8', 'pb-8', last && 'border-b border-border')
  if (full) {
    return (
      <section id={id} className={cn('scroll-mt-6', edge, className)}>
        {children}
      </section>
    )
  }
  return (
    <section id={id} className={cn('grid scroll-mt-6 grid-cols-[96px_minmax(0,1fr)] gap-x-6', edge, className)}>
      <div className={cn('sticky top-4 self-start', headFirst && 'pt-[5.5px]')}>
        <div className="flex items-center gap-2 text-sm leading-[21px] font-semibold">
          {kind && <Mark kind={kind} />}
          {name}
        </div>
        {hint && <div className="mt-1 pl-4 text-xs leading-[1.4] text-muted-foreground">{hint}</div>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  )
}
