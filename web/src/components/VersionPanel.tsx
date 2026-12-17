import { useEffect, useMemo, useState } from 'react'
import { X } from 'lucide-react'
import { BlockDiff } from '@/components/BlockDiff'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import {
  CAUSE_LABEL,
  useDoc,
  useRestore,
  useVersion,
  useVersions,
  type DocType,
  type VersionDetail,
} from '@/lib/api'
import { dateTime } from '@/lib/date'
import { cn } from '@/lib/utils'

/** 문서의 버전 목록을 오른쪽에서 여는 패널. 지난 버전과 지금 글을 비교하고 되돌린다. */
export function VersionPanel({
  type,
  period,
  open,
  onClose,
}: {
  type: DocType
  period: string
  open: boolean
  onClose: () => void
}) {
  const versions = useVersions(type, period, open)
  const [picked, setPicked] = useState<number | null>(null)
  const [confirm, setConfirm] = useState(false)

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !confirm) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, confirm, onClose])

  if (!open) return null
  return (
    <>
      <div className="fixed inset-0 z-30 bg-black/20" onMouseDown={onClose} aria-hidden />
      <aside
        role="complementary"
        aria-label="버전 기록"
        className="fixed inset-y-0 right-0 z-40 flex w-[34rem] max-w-full flex-col border-l border-border bg-background shadow-lg"
      >
        <div className="flex items-center justify-between border-b border-border px-5 py-3">
          <h2 className="text-sm font-semibold">버전 기록</h2>
          <Button size="sm" variant="ghost" onClick={onClose} aria-label="닫기">
            <X className="size-4" aria-hidden />
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {versions.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
          {versions.isError && <ErrorText>{versions.error.message}</ErrorText>}
          {versions.data && versions.data.length === 0 && (
            <p className="text-sm text-muted-foreground">아직 버전이 없습니다. 글을 만들거나 고치면 버전이 생깁니다.</p>
          )}
          {versions.data && versions.data.length > 0 && (
            <ul className="max-h-[18.5rem] divide-y divide-border overflow-y-auto rounded-lg border border-border">
              {versions.data.map((v, i) => (
                <li key={v.n}>
                  <button
                    type="button"
                    onClick={() => setPicked(picked === v.n ? null : v.n)}
                    aria-pressed={picked === v.n}
                    className={cn(
                      'grid w-full grid-cols-[2.5rem_1fr_auto] items-baseline gap-x-3 px-3 py-2 text-left text-sm hover:bg-accent/50',
                      picked === v.n && 'bg-accent',
                    )}
                  >
                    <span className="font-medium">v{v.n}</span>
                    <span className="min-w-0">
                      {CAUSE_LABEL[v.cause] ?? v.cause}
                      {i === 0 && <span className="ml-1.5 text-xs text-muted-foreground">(지금)</span>}
                      <span className="block truncate text-xs text-muted-foreground">
                        {v.element_key ?? (v.cause === 'generate' ? '여러 요소' : '문서 전체')}
                      </span>
                    </span>
                    <span className="text-xs text-muted-foreground">{dateTime(v.created_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {picked !== null && (
            <VersionCompare
              key={picked}
              type={type}
              period={period}
              n={picked}
              isLatest={versions.data?.[0]?.n === picked}
              onRestore={() => setConfirm(true)}
            />
          )}
        </div>
      </aside>
      {confirm && picked !== null && (
        <RestoreDialog
          type={type}
          period={period}
          n={picked}
          onClose={() => setConfirm(false)}
          onDone={() => {
            setConfirm(false)
            setPicked(null)
          }}
        />
      )}
    </>
  )
}

function VersionCompare({
  type,
  period,
  n,
  isLatest,
  onRestore,
}: {
  type: DocType
  period: string
  n: number
  isLatest: boolean
  onRestore: () => void
}) {
  const ver = useVersion(type, period, n)
  const now = useDoc(type, period)
  const rows = useMemo(() => (ver.data && now.data !== undefined ? compare(ver.data, now.data?.elements ?? []) : null), [ver.data, now.data])

  return (
    <section className="mt-5" aria-label={`v${n}과 지금 글 비교`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">v{n}과 지금 글의 차이</h3>
        <Button size="sm" variant="outline" onClick={onRestore} disabled={!ver.data}>
          이 버전으로 되돌리기
        </Button>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        문단마다 <span className="text-diff-del">− 빨간 줄</span>은 v{n}의 글, <span className="text-diff-add">+ 초록 줄</span>은 지금 글입니다. 진하게 칠한 곳이 바뀐 낱말입니다.
        {isLatest && ' (가장 최근 버전이라 지금 글과 같을 수 있습니다.)'}
      </p>
      {ver.isPending && <p className="mt-3 text-sm text-muted-foreground">불러오는 중…</p>}
      {ver.isError && <ErrorText>{ver.error.message}</ErrorText>}
      {rows && (
        <div className="mt-3 grid gap-3">
          {rows.changed.length === 0 && <p className="text-sm text-muted-foreground">지금 글과 같습니다.</p>}
          {rows.changed.map((r) => (
            <div key={r.key} className="rounded-md border border-border p-3">
              <div className="mb-1 text-xs font-medium text-muted-foreground">
                {r.key}
                {r.note && <span className="ml-1.5 font-normal">({r.note})</span>}
              </div>
              <BlockDiff before={r.before} after={r.after} />
            </div>
          ))}
          {rows.same > 0 && <p className="text-xs text-muted-foreground">같은 요소 {rows.same}개는 줄였습니다.</p>}
        </div>
      )}
    </section>
  )
}

function compare(ver: VersionDetail, now: { key: string; text: string }[]) {
  // '한글 내보내기' 섹션(kind export)은 지금 글 목록(문서 API)에 오지 않으므로 비교에서 뺀다.
  // 빼지 않으면 늘 '이 버전에만 있는 요소'로 보여 통째로 빨갛게 나온다.
  const verEls = ver.elements.filter((e) => e.kind !== 'export')
  const nowMap = new Map(now.map((e) => [e.key, e.text]))
  const verMap = new Map(verEls.map((e) => [e.key, e.text]))
  const keys = [...verEls.map((e) => e.key), ...now.filter((e) => !verMap.has(e.key)).map((e) => e.key)]
  const changed: { key: string; note?: string; before: string; after: string }[] = []
  let same = 0
  for (const key of keys) {
    const a = verMap.get(key)
    const b = nowMap.get(key)
    if (a === b) {
      same++
      continue
    }
    changed.push({
      key,
      note: a === undefined ? '지금 글에만 있는 요소' : b === undefined ? '이 버전에만 있는 요소' : undefined,
      before: a ?? '',
      after: b ?? '',
    })
  }
  return { changed, same }
}

function RestoreDialog({
  type,
  period,
  n,
  onClose,
  onDone,
}: {
  type: DocType
  period: string
  n: number
  onClose: () => void
  onDone: () => void
}) {
  const restore = useRestore(type, period)
  return (
    <Dialog
      open
      onClose={onClose}
      title={`v${n}으로 되돌릴까요?`}
      description="되돌린 것도 새 버전이 됩니다. 지금 글은 버전 기록에 그대로 남습니다."
    >
      <ErrorText>{restore.error?.message}</ErrorText>
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose}>
          취소
        </Button>
        <Button disabled={restore.isPending} onClick={() => restore.mutate(n, { onSuccess: onDone })}>
          되돌리기
        </Button>
      </div>
    </Dialog>
  )
}
