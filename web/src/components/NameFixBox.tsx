import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import type { NameGroup, UnresolvedNames } from '@/lib/api'

/** 알림장 하루 화면의 상자 주소(#이름 확인). 백엔드 `services/unresolved.BOX_KEY`와 같다. */
export const UNRESOLVED_ANCHOR = '이름 확인'

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** 메모 글 속 들린 이름을 고른 아이의 부르는 이름으로 바꾼다. 한 번에 훑어 바꾸므로 바뀐 글을 다시 바꾸지 않는다(긴 이름 먼저). */
export function fixNames(
  memo: string,
  groups: NameGroup[],
  picked: Map<string, number | null>,
  shortOf: Map<number, string>,
): string {
  const map = new Map<string, string>()
  for (const g of groups) {
    const id = picked.get(g.names.join('|'))
    const to = id == null ? undefined : shortOf.get(id)
    if (to) for (const n of g.names) map.set(n, to)
  }
  if (map.size === 0) return memo
  const re = new RegExp(
    [...map.keys()]
      .sort((a, b) => b.length - a.length)
      .map(escapeRe)
      .join('|'),
    'g',
  )
  return memo.replace(re, (m) => map.get(m) ?? m)
}

/**
 * 이름 정정 박스. 만든 뒤 그날 이름이 명단과 안 맞은 장면이 있을 때 '내용 입력' 아래에 붉게 나타난다.
 * 묶음마다 추정한 아이를 드롭다운으로 바꿀 수 있고, 버튼은 메모 글의 이름을 고쳐 모두 다시 만든다.
 */
export function NameFixBox({
  data,
  memo,
  busy,
  onFix,
}: {
  data: UnresolvedNames
  memo: string
  busy: boolean
  /** 고친 메모 글을 넘긴다. 부른 쪽이 저장하고 모두 다시 만든다. */
  onFix: (memo: string) => void
}) {
  const [override, setOverride] = useState<Record<string, number | null>>({})
  const key = (g: NameGroup) => g.names.join('|')
  const picked = new Map(data.groups.map((g) => [key(g), key(g) in override ? override[key(g)] : g.guess]))
  const shortOf = new Map(data.children.map((c) => [c.id, c.short_name]))
  const next = fixNames(memo, data.groups, picked, shortOf)
  const changed = next !== memo
  // '새 아이'로 둔 이름이 있으면 제출하지 않는다(먼저 아이 관리에서 등록해야 한다)
  const newNames = data.groups.filter((g) => picked.get(key(g)) == null).map((g) => g.names.join(' · '))

  return (
    <section
      id={UNRESOLVED_ANCHOR}
      aria-label="이름 확인"
      className="mt-6 scroll-mt-6 rounded-lg border border-destructive bg-destructive/5 p-4"
    >
      <h2 className="text-sm font-semibold text-destructive">
        현재 반에 등록되지 않은 이름 {data.groups.length}개를 발견했습니다
      </h2>
      <p className="mt-1 text-[13px] leading-[19.5px]">
        오타라면 아래에서 맞는 아이를 골라 고치고, 새로 온 아이라면{' '}
        <Link to="/children" className="underline">
          아이 관리
        </Link>
        에서 등록한 뒤 다시 만들어 주세요. 자세한 수정은 내용 입력에서 직접 할 수 있습니다.
      </p>
      <ul className="mt-3 grid gap-2">
        {data.groups.map((g) => {
          const missing = !g.names.some((n) => memo.includes(n))
          const value = picked.get(key(g))
          return (
            <li key={key(g)} className="rounded-md border border-border bg-background px-3 py-2">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                <span className="min-w-0 flex-1 text-sm">
                  <span className="font-medium">{g.names.join(' · ')}</span>
                  <span className="ml-2 text-xs text-muted-foreground">장면 {g.count}개</span>
                </span>
                <span aria-hidden className="text-muted-foreground">
                  →
                </span>
                <select
                  aria-label={`${g.names.join(', ')}에 해당하는 아이`}
                  value={value == null ? '' : String(value)}
                  disabled={busy}
                  onChange={(e) =>
                    setOverride((o) => ({
                      ...o,
                      [key(g)]: e.target.value ? Number(e.target.value) : null,
                    }))
                  }
                  className="h-9 w-48 rounded-md border border-input bg-background px-2 text-sm"
                >
                  <option value="">새 아이</option>
                  {data.children.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              {missing && (
                <p className="mt-1 text-xs text-muted-foreground">내용 입력에서 찾지 못했어요 — 직접 고쳐 주세요</p>
              )}
            </li>
          )
        })}
      </ul>
      {newNames.length > 0 ? (
        <p className="mt-2 text-xs text-destructive">
          새 아이({newNames.join(', ')})가 있어 진행할 수 없습니다. 아이 관리에서 먼저 등록한 뒤 위 '모두 다시 만들기'를
          누르세요.
        </p>
      ) : (
        !changed && <p className="mt-2 text-xs text-muted-foreground">고칠 이름이 없습니다.</p>
      )}
      <div className="mt-3 flex justify-end">
        <Button size="sm" disabled={busy || !changed || newNames.length > 0} onClick={() => onFix(next)}>
          이름 고치고 다시 만들기
        </Button>
      </div>
    </section>
  )
}
