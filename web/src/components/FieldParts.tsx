import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { FieldStatus, useAutoField } from '@/features/notice/useAutoField'

/** 저장 상태. `below`면 칸 아래 오른쪽(11px, 최소 높이 16px)에 블록으로 둔다. */
export function SaveState({ status, error, below }: { status: FieldStatus; error: string; below?: boolean }) {
  const text =
    status === 'saving' ? '저장 중…' : status === 'saved' ? '저장됨' : status === 'error' ? error || '저장하지 못했습니다' : ''
  return (
    <span
      aria-live="polite"
      className={cn(
        'text-[11px] leading-4',
        below && 'mt-1 block min-h-4 text-right',
        status === 'error' ? 'text-destructive' : 'text-muted-foreground',
      )}
    >
      {text}
    </span>
  )
}

export function Conflict({ field }: { field: ReturnType<typeof useAutoField> }) {
  if (!field.conflict) return null
  return (
    <div role="alert" className="mt-2 rounded-md border border-border bg-muted/50 p-3 text-sm">
      <p className="font-medium">다른 곳에서 먼저 고쳤습니다</p>
      <p className="mt-1 max-h-24 overflow-y-auto text-xs whitespace-pre-wrap text-muted-foreground">{field.conflict.text}</p>
      <div className="mt-2 flex gap-2">
        <Button size="sm" onClick={field.resolveOverwrite}>
          내 글로 덮어쓰기
        </Button>
        <Button size="sm" variant="outline" onClick={field.resolveTakeCurrent}>
          지금 글 받기
        </Button>
      </div>
    </div>
  )
}
