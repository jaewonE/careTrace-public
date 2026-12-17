import type { ReactNode } from 'react'
import { Check, Copy, Pencil } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { MoreMenu, type MenuItem } from '@/components/MoreMenu'
import { Tag } from '@/components/Tag'
import { CAUSE_LABEL, type LastVersion } from '@/lib/api'
import { cn } from '@/lib/utils'

/** ISO 시각 → "11/13 14:20" (지역 시각, 읽을 수 없으면 원문) */
export function shortTime(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`
}

/** "v3 · 고침 · 11/13 14:20". 주어지면 눌러서 버전 기록을 연다. */
export function VersionLabel({ v, onOpen }: { v: LastVersion; onOpen?: () => void }) {
  const text = `v${v.n} · ${CAUSE_LABEL[v.cause] ?? v.cause} · ${shortTime(v.created_at)}`
  const cls = 'shrink-0 text-[11px] leading-[16.5px] font-normal text-muted-foreground'
  if (!onOpen) return <span className={cls}>{text}</span>
  return (
    <button type="button" onClick={onOpen} title="버전 기록 열기" className={cn(cls, 'underline-offset-2 hover:underline')}>
      {text}
    </button>
  )
}

/**
 * 항목 머리: 제목(14px 600) · 버전 · `고침` 태그 … 오른쪽 고치기·복사·⋯ (32×32 ghost 아이콘).
 * 아이콘 버튼은 해당 핸들러가 있을 때만 나온다. `avatar`는 아이 제목용 24px 아바타 자리.
 */
export function ItemHeader({
  title,
  avatar,
  lastVersion,
  onOpenVersions,
  edited,
  onEdit,
  onCopy,
  copied,
  menu,
  extra,
  hideActions,
  className,
}: {
  title: ReactNode
  avatar?: ReactNode
  lastVersion?: LastVersion | null
  onOpenVersions?: () => void
  edited?: boolean
  onEdit?: () => void
  onCopy?: () => void
  copied?: boolean
  /** ⋯ 메뉴 항목. 비어 있으면 ⋯ 버튼을 그리지 않는다 */
  menu?: MenuItem[]
  /** 아이콘 버튼 앞에 놓을 것(기존 `actions`) */
  extra?: ReactNode
  /** 편집 중 등 오른쪽 버튼을 숨긴다 */
  hideActions?: boolean
  className?: string
}) {
  return (
    <div className={cn('mb-2 flex min-h-8 flex-wrap items-center gap-2', className)}>
      {avatar}
      <div className="min-w-0 text-sm leading-[21px] font-semibold">{title}</div>
      {lastVersion && <VersionLabel v={lastVersion} onOpen={onOpenVersions} />}
      {edited && <Tag>고침</Tag>}
      <div className="flex-1" />
      {!hideActions && (
        <div className="flex shrink-0 items-center gap-2">
          {extra}
          {onEdit && (
            <Button variant="ghost" size="icon" onClick={onEdit} aria-label="고치기" title="고치기">
              <Pencil className="size-4" aria-hidden />
            </Button>
          )}
          {onCopy && (
            <Button variant="ghost" size="icon" onClick={onCopy} aria-label={copied ? '복사됨' : '복사'} title={copied ? '복사됨' : '복사'}>
              {copied ? <Check className="size-4 text-success" aria-hidden /> : <Copy className="size-4" aria-hidden />}
            </Button>
          )}
          {menu && menu.length > 0 && <MoreMenu items={menu} />}
        </div>
      )}
    </div>
  )
}
