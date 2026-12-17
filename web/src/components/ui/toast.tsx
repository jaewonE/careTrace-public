import type React from 'react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { CircleAlert, Info, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

type ToastKind = 'error' | 'info'
type ToastAction = { label: string; onClick: () => void }
type Toast = { id: number; message: string; kind: ToastKind; action?: ToastAction }
type ShowToast = (message: string, kind?: ToastKind, action?: ToastAction) => void
const ToastContext = createContext<ShowToast | null>(null)

function ToastMessage({ toast, remove }: { toast: Toast; remove: (id: number) => void }) {
  const [closing, setClosing] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setClosing(true), toast.action ? 6000 : 2500)
    return () => clearTimeout(timer)
  }, [toast.action])
  useEffect(() => {
    if (!closing) return
    const timer = setTimeout(() => remove(toast.id), 200)
    return () => clearTimeout(timer)
  }, [closing, remove, toast.id])

  const Icon = toast.kind === 'error' ? CircleAlert : Info
  return (
    <div
      className={cn(
        toast.action && 'cursor-pointer',
        'toast pointer-events-auto flex items-start gap-2 rounded-lg border bg-card p-3 text-sm shadow-sm',
        toast.kind === 'error' ? 'border-destructive/30 text-destructive' : 'text-card-foreground',
      )}
      data-closing={closing}
      {...(toast.action
        ? {
            onClick: (e: React.MouseEvent) => {
              // 안의 단추(닫기 등)는 제 일을 하고, 그 밖의 알림 곳곳을 누르면 단추와 같은 동작을 한다
              if ((e.target as HTMLElement).closest('button')) return
              toast.action?.onClick()
              setClosing(true)
            },
            title: toast.action.label,
          }
        : {})}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="whitespace-pre-line break-words leading-relaxed">{toast.message}</p>
        {toast.action && (
          <Button variant="outline" size="sm" className="mt-2 text-foreground" onClick={toast.action.onClick}>
            {toast.action.label}
          </Button>
        )}
      </div>
      <Button variant="ghost" size="sm" className="h-8 w-8 shrink-0 px-0" aria-label="알림 닫기" onClick={() => setClosing(true)}>
        <X className="size-4" aria-hidden />
      </Button>
    </div>
  )
}

/** 화면을 옮겨도 알림은 유지되며, 각각 2.5초 뒤 닫힌다(단추가 있는 알림은 6초). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(0)
  const show = useCallback<ShowToast>((message, kind = 'info', action) => {
    const id = ++nextId.current
    setToasts((items) => [...items, { id, message, kind, action }])
  }, [])
  const remove = useCallback((id: number) => setToasts((items) => items.filter((item) => item.id !== id)), [])

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        role="status"
        aria-live="polite"
        aria-atomic="false"
        aria-relevant="additions text"
        aria-label="알림"
        className="pointer-events-none fixed top-4 right-4 z-50 flex max-h-[calc(100dvh-2rem)] w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 overflow-x-hidden overflow-y-auto"
      >
        {toasts.map((toast) => <ToastMessage key={toast.id} toast={toast} remove={remove} />)}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const show = useContext(ToastContext)
  if (!show) throw new Error('ToastProvider 안에서 알림을 사용해 주세요.')
  return show
}
