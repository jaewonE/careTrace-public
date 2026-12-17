import type { ReactNode } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/**
 * 화면 머리: `‹ 제목 ›`(20px/30px 600) + 오른쪽 슬롯(버전·내보내기·⋯). 아래 24px.
 * 날짜 입력·"오늘/이번 주/이번 달" 버튼은 여기에 넣지 않는다.
 */
export function PageHeader({
  title,
  onPrev,
  onNext,
  prevLabel = '이전',
  nextLabel = '다음',
  right,
  tight,
  className,
}: {
  title: ReactNode
  onPrev?: () => void
  onNext?: () => void
  prevLabel?: string
  nextLabel?: string
  right?: ReactNode
  /** 아래 여백을 24px 대신 4px로(바로 아래 부가 정보가 붙을 때) */
  tight?: boolean
  className?: string
}) {
  return (
    <header className={cn('flex items-center justify-between gap-3', tight ? 'mb-1' : 'mb-6', className)}>
      <div className="flex min-w-0 items-center gap-1">
        <Button variant="ghost" size="icon" onClick={onPrev} disabled={!onPrev} aria-label={prevLabel} title={prevLabel}>
          <ChevronLeft className="size-4" aria-hidden />
        </Button>
        <h1 className="text-xl leading-[30px] font-semibold tracking-[-0.025em]">{title}</h1>
        <Button variant="ghost" size="icon" onClick={onNext} disabled={!onNext} aria-label={nextLabel} title={nextLabel}>
          <ChevronRight className="size-4" aria-hidden />
        </Button>
      </div>
      {right && <div className="flex shrink-0 items-center gap-2">{right}</div>}
    </header>
  )
}
