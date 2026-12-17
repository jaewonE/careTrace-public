import { useRef, type KeyboardEvent, type ReactNode } from 'react'
import { MoreHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Popover } from '@/components/Popover'
import { cn } from '@/lib/utils'

export interface MenuItem {
  label: ReactNode
  onSelect: () => void
  disabled?: boolean
  destructive?: boolean
  icon?: ReactNode
}

/**
 * ⋯ 메뉴. 트리거 32×32 ghost, 패널은 트리거 아래 4px·최소 180px.
 * 키보드: 열면 첫 항목에 포커스, ↑↓ 이동, Home/End, Enter·Space 선택, Esc 닫기(트리거로 복귀), Tab도 닫기.
 */
export function MoreMenu({
  items,
  label = '더보기',
  align = 'right',
}: {
  items: MenuItem[]
  label?: string
  align?: 'left' | 'right'
}) {
  const list = useRef<HTMLDivElement>(null)

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>, close: () => void) {
    const btns = Array.from(list.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])
    const i = btns.indexOf(document.activeElement as HTMLButtonElement)
    const go = (n: number) => {
      e.preventDefault()
      btns[(n + btns.length) % btns.length]?.focus()
    }
    if (e.key === 'ArrowDown') go(i + 1)
    else if (e.key === 'ArrowUp') go(i < 0 ? btns.length - 1 : i - 1)
    else if (e.key === 'Home') go(0)
    else if (e.key === 'End') go(btns.length - 1)
    else if (e.key === 'Tab') close()
  }

  return (
    <Popover
      role="menu"
      align={align}
      panelClassName="min-w-[180px] p-1"
      trigger={(p) => (
        <Button variant="ghost" size="icon" aria-label={label} title={label} {...p}>
          <MoreHorizontal className="size-4" aria-hidden />
        </Button>
      )}
    >
      {(close) => (
        <div
          ref={(el) => {
            list.current = el
            // 열릴 때 첫 항목에 포커스
            if (el && !el.contains(document.activeElement)) el.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
          }}
          onKeyDown={(e) => onKeyDown(e, close)}
        >
          {items.map((it, i) => (
            <button
              key={i}
              type="button"
              role="menuitem"
              disabled={it.disabled}
              onClick={() => {
                close()
                it.onSelect()
              }}
              className={cn(
                'flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-[13px] leading-5 transition-colors',
                'hover:bg-accent focus-visible:bg-accent focus-visible:outline-none disabled:pointer-events-none disabled:opacity-50',
                it.destructive && 'text-destructive',
              )}
            >
              {it.icon}
              {it.label}
            </button>
          ))}
        </div>
      )}
    </Popover>
  )
}
