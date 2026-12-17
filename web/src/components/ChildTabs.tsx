import type { MutableRefObject } from 'react'
import { ChildAvatar, type AvatarChild } from '@/components/ChildAvatar'
import { cn } from '@/lib/utils'

/** normal=보통, unwritten=미작성(muted), none=없는 데이터(45% 혼합), absent=결석·가정보육(destructive + 낱말) */
export type TabState = 'normal' | 'unwritten' | 'none' | 'absent'

export interface ChildTab {
  id: string | number
  name: string
  /** 아바타를 그릴 아이. 없으면 아바타 없음(예: "공통" 탭) */
  child?: AvatarChild
  state?: TabState
  /** 이름 옆 작은 낱말(결석·가정보육 등) */
  word?: string
  /** state가 absent일 때만: true면 알림장 없는 아이처럼 흐리게(빨간 글씨는 유지), false면 흐리지 않게. 안 주면 지금 모습(아바타만 흐림) */
  dim?: boolean
}

const STATE: Record<TabState, string> = {
  normal: 'text-foreground',
  unwritten: 'text-muted-foreground [&_.av]:opacity-70',
  none: 'text-[color-mix(in_oklch,var(--muted-foreground)_45%,transparent)] [&_.av]:opacity-45',
  absent: 'text-destructive [&_.av]:opacity-50',
}

const ABSENT_DIM = 'text-[color-mix(in_oklch,var(--destructive)_45%,transparent)] [&_.av]:opacity-45'

/** 아이 밑줄 탭. 13px, 선택은 아래 2px foreground, 하단 1px 경계. */
export function ChildTabs({
  tabs,
  value,
  onChange,
  tabRefs,
  label = '아이',
  className,
}: {
  tabs: ChildTab[]
  value: string | number | null
  /** 두 번째 인자는 눌린 탭 버튼(팝오버를 그 아래에 붙일 때 쓴다) */
  onChange: (id: string | number, el: HTMLButtonElement) => void
  /** 탭 버튼을 id로 찾을 수 있게 모아 준다(선택된 탭 아래에 팝오버를 붙일 때) */
  tabRefs?: MutableRefObject<Map<string | number, HTMLButtonElement>>
  label?: string
  className?: string
}) {
  return (
    <div role="tablist" aria-label={label} className={cn('no-scrollbar flex gap-0.5 overflow-x-auto border-b border-border', className)}>
      {tabs.map((t) => {
        const on = t.id === value
        return (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={on}
            ref={(el) => {
              if (!tabRefs) return
              if (el) tabRefs.current.set(t.id, el)
              else tabRefs.current.delete(t.id)
            }}
            onClick={(e) => onChange(t.id, e.currentTarget)}
            className={cn(
              '-mb-px inline-flex items-center gap-1.5 border-b-2 border-transparent px-2.5 py-2 text-[13px] whitespace-nowrap',
              'focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none',
              t.state === 'absent' && t.dim !== undefined ? (t.dim ? ABSENT_DIM : 'text-destructive') : STATE[t.state ?? 'normal'],
              on && 'border-foreground font-medium',
            )}
          >
            {t.child && <ChildAvatar child={t.child} size={20} className="av" />}
            {t.name}
            {t.word && <small className="text-[11px] font-normal">{t.word}</small>}
          </button>
        )
      })}
    </div>
  )
}
