import { useMemo } from 'react'
import { diffLines, diffWords } from 'diff'
import { cn } from '@/lib/utils'

/** 줄 단위 비교: 바뀐 줄만 색으로 보이고, 같은 줄은 그대로 둔다. */
export function LineDiff({ before, after }: { before: string; after: string }) {
  const parts = useMemo(() => diffLines(before, after), [before, after])
  if (before === after) return <p className="text-sm text-muted-foreground">지금 블록과 같습니다.</p>
  return (
    <div className="overflow-hidden rounded-md border border-border font-mono text-xs leading-relaxed">
      {parts.map((p, i) =>
        p.value
          .replace(/\n$/, '')
          .split('\n')
          .map((line, j) => (
            <div
              key={`${i}-${j}`}
              className={cn(
                'flex gap-2 px-2 whitespace-pre-wrap',
                p.added && 'bg-diff-add/10 text-diff-add',
                p.removed && 'bg-diff-del/10 text-diff-del',
              )}
            >
              <span aria-hidden className="w-3 shrink-0 select-none">
                {p.added ? '+' : p.removed ? '-' : ''}
              </span>
              <span className="min-w-0">{line || ' '}</span>
            </div>
          )),
      )}
    </div>
  )
}

/** 낱말 단위 비교. side=false면 한 글에 겹쳐 보이고, true면 이전·새 글을 나란히 보인다. */
export function WordDiff({ before, after, side }: { before: string; after: string; side: boolean }) {
  const parts = useMemo(() => diffWords(before, after), [before, after])
  const box = 'rounded-md border border-border p-3 text-sm leading-relaxed whitespace-pre-wrap'
  if (!side) {
    return (
      <p className={box}>
        {parts.map((p, i) =>
          p.removed ? (
            <del key={i} className="text-diff-del">{p.value}</del>
          ) : p.added ? (
            <ins key={i} className="text-diff-add">{p.value}</ins>
          ) : (
            <span key={i}>{p.value}</span>
          ),
        )}
      </p>
    )
  }
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div>
        <div className="mb-1 text-xs font-medium text-muted-foreground">이전 글</div>
        <p className={box}>
          {parts.map((p, i) =>
            p.added ? null : p.removed ? (
              <del key={i} className="text-diff-del">{p.value}</del>
            ) : (
              <span key={i}>{p.value}</span>
            ),
          )}
        </p>
      </div>
      <div>
        <div className="mb-1 text-xs font-medium text-muted-foreground">새 글</div>
        <p className={box}>
          {parts.map((p, i) =>
            p.removed ? null : p.added ? (
              <ins key={i} className="text-diff-add">{p.value}</ins>
            ) : (
              <span key={i}>{p.value}</span>
            ),
          )}
        </p>
      </div>
    </div>
  )
}
