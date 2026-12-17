import { createPortal } from 'react-dom'
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

export interface TriggerProps {
  onClick: () => void
  'aria-haspopup': 'menu' | 'dialog'
  'aria-expanded': boolean
  'aria-controls': string | undefined
}

/**
 * 트리거 아래 4px에 뜨는 패널. 바깥 클릭·Esc로 닫히고(Esc는 트리거로 포커스 복귀) 새 라이브러리 없이 동작한다.
 * 기본은 팝오버(최소 260px, padding 12px). 메뉴는 MoreMenu가 `role="menu"`로 쓴다.
 */
export function Popover({
  trigger,
  children,
  role = 'dialog',
  align = 'right',
  panelClassName,
  className,
}: {
  trigger: (props: TriggerProps, open: boolean) => ReactNode
  /** 함수로 주면 close를 받는다 */
  children: ReactNode | ((close: () => void) => ReactNode)
  role?: 'dialog' | 'menu'
  align?: 'left' | 'right'
  panelClassName?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const id = useId()
  const close = useCallback(() => setOpen(false), [])

  useEffect(() => {
    if (!open) return
    function onDown(e: MouseEvent) {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  function onKeyDown(e: KeyboardEvent) {
    if (e.key !== 'Escape' || !open) return
    e.stopPropagation()
    setOpen(false)
    root.current?.querySelector<HTMLElement>('[aria-haspopup]')?.focus()
  }

  return (
    <div ref={root} className={cn('relative inline-flex', className)} onKeyDown={onKeyDown}>
      {trigger(
        {
          onClick: () => setOpen((v) => !v),
          'aria-haspopup': role === 'menu' ? 'menu' : 'dialog',
          'aria-expanded': open,
          'aria-controls': open ? id : undefined,
        },
        open,
      )}
      {open && (
        <div
          id={id}
          role={role}
          className={cn(
            'absolute top-full z-50 mt-1 min-w-[260px] rounded-lg border border-border bg-background p-3 shadow-[0_4px_16px_rgba(0,0,0,.08)]',
            align === 'right' ? 'right-0' : 'left-0',
            panelClassName,
          )}
        >
          {typeof children === 'function' ? children(close) : children}
        </div>
      )}
    </div>
  )
}

/** 스크롤로 앵커가 이만큼(px) 넘게 움직이면 AnchorPopover를 닫는다. */
const SCROLL_CLOSE_PX = 4

/**
 * 앵커 요소(예: 탭 버튼) 바로 아래 4px에 뜨는 패널. 탭 줄처럼 넘침을 자르는 부모 밖으로 나오도록 body에 그린다.
 * 아래 공간이 모자라고 위 공간이 더 넓으면 위로 뜬다. 어느 쪽에도 다 안 들어가면 더 넓은 쪽에 두고 높이를 줄여 스크롤되게 한다.
 * 왼쪽은 앵커에 맞추되 화면 안으로 밀어 넣는다. 바깥 클릭·Esc로 닫힌다(Esc는 앵커로 포커스 복귀).
 * 스크롤로 앵커가 4px 넘게 움직이면 닫힌다.
 */
export function AnchorPopover({
  anchor,
  onClose,
  label,
  children,
}: {
  anchor: HTMLElement
  onClose: () => void
  label: string
  children: ReactNode
}) {
  const panel = useRef<HTMLDivElement>(null)
  const startTop = useRef(anchor.getBoundingClientRect().top) // 열 때 앵커 위치. 리렌더로 바뀌지 않게 ref에 둔다
  const [pos, setPos] = useState<{ top: number; left: number; maxHeight?: number } | null>(null)

  useLayoutEffect(() => {
    const r = anchor.getBoundingClientRect()
    startTop.current = r.top
    const w = panel.current?.offsetWidth ?? 260
    const h = panel.current?.offsetHeight ?? 0 // 첫 렌더는 maxHeight 없이 잰다
    const below = window.innerHeight - r.bottom - 8
    const above = r.top - 8
    const left = Math.min(window.innerWidth - w - 8, Math.max(8, r.left))
    const placeAbove = h + 4 > below && above > below
    const room = (placeAbove ? above : below) - 4
    const fits = h <= room
    const height = fits ? h : room
    let top = placeAbove ? r.top - 4 - height : r.bottom + 4
    top = Math.max(8, Math.min(top, window.innerHeight - 8 - height))
    setPos({ top, left, maxHeight: fits ? undefined : room })
  }, [anchor])

  useEffect(() => {
    function onScroll(e: Event) {
      const t = e.target as Node
      if (panel.current?.contains(t)) return
      if (Math.abs(anchor.getBoundingClientRect().top - startTop.current) > SCROLL_CLOSE_PX) onClose()
    }
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      if (panel.current?.contains(t) || anchor.contains(t)) return
      onClose()
    }
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      onClose()
      anchor.focus()
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', onClose)
    window.addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', onClose)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [anchor, onClose])

  return createPortal(
    <div
      ref={panel}
      role="dialog"
      aria-label={label}
      style={{
        top: pos?.top ?? 0,
        left: pos?.left ?? 0,
        maxHeight: pos?.maxHeight,
        overflowY: pos?.maxHeight ? 'auto' : undefined,
        visibility: pos ? 'visible' : 'hidden',
      }}
      className="fixed z-50 min-w-[260px] rounded-lg border border-border bg-background p-3 shadow-[0_4px_16px_rgba(0,0,0,.08)]"
    >
      {children}
    </div>,
    document.body,
  )
}
