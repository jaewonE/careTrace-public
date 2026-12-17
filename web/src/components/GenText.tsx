import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

/** 만든 글 본문: 상자 없는 평문 14px/1.8, 최대 44em. */
export function GenText({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn('max-w-[44em] text-sm leading-[1.8] tracking-normal whitespace-pre-wrap', className)} {...props} />
}
