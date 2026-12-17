import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** 문서 화면(알림장·보육 일지·관찰 일지)의 공통 폭: 최대 1248px(832px의 150%). 좌우 40px 패딩은 그대로. */
export const PAGE_MAX = 'max-w-[1248px]'

export function PageFrame({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn('mx-auto px-10 py-8', PAGE_MAX, className)}>{children}</div>
}
