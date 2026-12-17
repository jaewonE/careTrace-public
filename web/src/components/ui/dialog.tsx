import { useEffect, useRef, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** 브라우저 기본 <dialog>를 쓴 대화 상자. 열려 있을 때만 그린다(닫으면 안의 상태가 사라진다). */
export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  className,
}: {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  children: ReactNode
  className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current
    if (open && el && !el.open) el.showModal()
  }, [open])
  if (!open) return null
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onMouseDown={(e) => {
        if (e.target === ref.current) onClose()
      }}
      className={cn(
        'm-auto w-[28rem] max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-background p-0 text-foreground shadow-lg',
        'backdrop:bg-black/30',
        className,
      )}
    >
      <div className="grid max-h-[85vh] gap-4 overflow-y-auto p-5">
        <div>
          <h2 className="text-base font-semibold tracking-tight">{title}</h2>
          {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function ErrorText({ children }: { children?: ReactNode }) {
  if (!children) return null
  return (
    <p role="alert" className="text-sm text-destructive">
      {children}
    </p>
  )
}
