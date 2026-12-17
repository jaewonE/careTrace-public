import { useLayoutEffect, useRef, type Ref, type TextareaHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

/** 내용에 맞춰 높이가 늘어나는 textarea */
export function AutoTextarea({
  className,
  value,
  minRows = 3,
  gen,
  ref,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  minRows?: number
  /** 만든 글 고치기: 본문과 같은 행간 1.8, 최대 44em */
  gen?: boolean
   ref?: Ref<HTMLTextAreaElement> }) {
  const inner = useRef<HTMLTextAreaElement | null>(null)
  useLayoutEffect(() => {
    const el = inner.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [value])
  return (
    <textarea
      {...props}
      ref={(el) => {
        inner.current = el
        if (typeof ref === 'function') ref(el)
        else if (ref) ref.current = el
      }}
      rows={minRows}
      value={value}
      className={cn(
        'block w-full resize-none overflow-hidden rounded-md border border-input bg-background px-3 py-2 text-sm transition-colors',
        gen ? 'max-w-[44em] leading-[1.8]' : 'leading-[1.6]',
        'placeholder:text-muted-foreground placeholder:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none',
        className,
      )}
    />
  )
}
