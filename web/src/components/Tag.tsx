import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

/** 작은 상태 표시(고침·바뀜·자동 고름 …). 높이 20px, 부모 행간을 물려받지 않는다. */
export function Tag({ className, ...props }: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        'inline-flex h-5 shrink-0 items-center rounded-sm bg-muted px-1.5 text-[11px] leading-4 font-normal whitespace-nowrap text-muted-foreground',
        className,
      )}
      {...props}
    />
  )
}
