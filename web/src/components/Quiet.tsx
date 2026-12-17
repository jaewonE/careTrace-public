import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

/** 조용한 안내 13px. 앞에 탭·제목이 있으면 `afterHead`로 위 8px을 준다. */
export function Quiet({
  afterHead,
  className,
  ...props
}: HTMLAttributes<HTMLParagraphElement> & { afterHead?: boolean }) {
  return <p className={cn('text-[13px] leading-[19.5px] text-muted-foreground', afterHead && 'mt-2', className)} {...props} />
}
