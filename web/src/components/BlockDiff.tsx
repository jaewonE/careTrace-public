import { Fragment, useMemo } from 'react'
import { diffLines, diffWords } from 'diff'
import { cn } from '@/lib/utils'

type Row =
  | { kind: 'same'; text: string }
  | { kind: 'del' | 'add'; text: string; parts?: { value: string; hit: boolean }[] }
  | { kind: 'gap'; count: number }

/** 같은 줄을 앞뒤 몇 줄만 남기고 접는다. */
const CONTEXT = 1

/**
 * 코드 편집기의 차이 보기처럼 문단(줄) 단위로 나눠 보인다.
 * 지운 문단은 빨간 줄(−), 더한 문단은 초록 줄(+)이고, 짝이 맞는 두 줄 안에서는 바뀐 낱말만 진하게 칠한다.
 * 바뀌지 않은 문단은 바뀐 곳 앞뒤 한 줄만 남기고 접는다.
 */
export function BlockDiff({ before, after }: { before: string; after: string }) {
  const rows = useMemo(() => buildRows(before, after), [before, after])
  return (
    <div className="overflow-hidden rounded-md border border-border text-sm leading-relaxed">
      {rows.map((r, i) => {
        if (r.kind === 'gap') {
          return (
            <div key={i} className="bg-muted px-3 py-0.5 text-xs text-muted-foreground">
              ⋯ 같은 문단 {r.count}개
            </div>
          )
        }
        const sign = r.kind === 'del' ? '−' : r.kind === 'add' ? '+' : ''
        return (
          <div
            key={i}
            className={cn(
              'flex gap-2 border-l-2 px-2 py-0.5',
              r.kind === 'same' && 'border-transparent',
              r.kind === 'del' && 'border-diff-del bg-diff-del/8',
              r.kind === 'add' && 'border-diff-add bg-diff-add/8',
            )}
          >
            <span
              aria-hidden
              className={cn(
                'w-3 shrink-0 select-none text-center text-xs leading-[inherit]',
                r.kind === 'del' && 'text-diff-del',
                r.kind === 'add' && 'text-diff-add',
              )}
            >
              {sign}
            </span>
            <span className="sr-only">{r.kind === 'del' ? '지운 문단: ' : r.kind === 'add' ? '더한 문단: ' : ''}</span>
            <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">
              {r.kind !== 'same' && r.parts
                ? r.parts.map((p, j) => (
                    <Fragment key={j}>
                      {p.hit ? (
                        <mark
                          className={cn(
                            'rounded-sm text-inherit',
                            r.kind === 'del' ? 'bg-diff-del/25 line-through decoration-diff-del/60' : 'bg-diff-add/25',
                          )}
                        >
                          {p.value}
                        </mark>
                      ) : (
                        p.value
                      )}
                    </Fragment>
                  ))
                : r.text || ' '}
            </span>
          </div>
        )
      })}
    </div>
  )
}

function splitLines(v: string) {
  return v.replace(/\n$/, '').split('\n')
}

/** 두 줄이 이만큼 비슷해야(같은 어절 비율) 짝으로 본다. */
const PAIR_MIN = 0.6
/** 어절이 4개 이하인 짧은 줄이 낀 쌍은 우연히 겹치기 쉬워 더 엄격하게 본다. */
const PAIR_MIN_SHORT = 0.75
const SHORT_WORDS = 4
/** 지운 줄 수 × 더한 줄 수가 이보다 크면 짝짓기를 하지 않고 통째로 보인다. */
const PAIR_LIMIT = 400

/** 글자·숫자가 있는 어절 목록 */
function words(v: string) {
  return v.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w))
}

/** 두 어절 목록의 최장 공통 부분열 길이 */
function lcs(a: string[], b: string[]) {
  let prev = new Array(b.length + 1).fill(0)
  for (const x of a) {
    const cur = [0]
    for (let j = 0; j < b.length; j++) cur.push(x === b[j] ? prev[j] + 1 : Math.max(prev[j + 1], cur[j]))
    prev = cur
  }
  return prev[b.length]
}

/**
 * 유사도는 어절(공백으로 나눈 낱말) 단위: 순서를 지킨 같은 어절 수 ×2 ÷ 두 줄 어절 수 합.
 * diffWords는 한글을 글자 하나씩 비교해 서로 다른 문단도 비슷하게 보이므로 유사도에는 쓰지 않고 강조에만 쓴다.
 */
function wordParts(a: string, b: string) {
  const wa = words(a)
  const wb = words(b)
  const total = wa.length + wb.length
  const min = Math.min(wa.length, wb.length) <= SHORT_WORDS ? PAIR_MIN_SHORT : PAIR_MIN
  const sim = total ? (lcs(wa, wb) * 2) / total : 0
  return { w: sim >= min ? diffWords(a, b) : [], sim, min }
}

/** 순서를 지키며 비슷한 줄끼리만 짝짓는다(유사도 합이 최대가 되는 정렬). 짝은 − 다음 바로 +, 나머지는 원래 위치 순서. */
function pairRows(dels: string[], adds: string[]): Row[] {
  const n = dels.length
  const m = adds.length
  const plain = (): Row[] => [
    ...dels.map((t): Row => ({ kind: 'del', text: t })),
    ...adds.map((t): Row => ({ kind: 'add', text: t })),
  ]
  if (n * m > PAIR_LIMIT) return plain()
  const sims: ({ w: ReturnType<typeof diffWords>; sim: number; min: number } | null)[][] = []
  for (let i = 0; i < n; i++) {
    sims.push([])
    for (let j = 0; j < m; j++) {
      const r = dels[i] && adds[j] ? wordParts(dels[i], adds[j]) : null
      sims[i].push(r && r.sim >= r.min ? r : null)
    }
  }
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) {
      const s = sims[i][j]
      dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1], s ? s.sim + dp[i + 1][j + 1] : -1)
    }
  const out: Row[] = []
  let i = 0
  let j = 0
  while (i < n || j < m) {
    const s = i < n && j < m ? sims[i][j] : null
    if (s && dp[i][j] === s.sim + dp[i + 1][j + 1]) {
      out.push(
        { kind: 'del', text: dels[i], parts: s.w.filter((p) => !p.added).map((p) => ({ value: p.value, hit: !!p.removed })) },
        { kind: 'add', text: adds[j], parts: s.w.filter((p) => !p.removed).map((p) => ({ value: p.value, hit: !!p.added })) },
      )
      i++
      j++
    } else if (i < n && (j >= m || dp[i][j] === dp[i + 1][j])) {
      out.push({ kind: 'del', text: dels[i++] })
    } else {
      out.push({ kind: 'add', text: adds[j++] })
    }
  }
  return out
}

function buildRows(before: string, after: string): Row[] {
  const raw: Row[] = []
  const chunks = diffLines(before, after)
  for (let i = 0; i < chunks.length; i++) {
    const c = chunks[i]
    if (!c.added && !c.removed) {
      for (const t of splitLines(c.value)) raw.push({ kind: 'same', text: t })
      continue
    }
    // 지운 덩어리 바로 뒤에 더한 덩어리가 오면 비슷한 줄끼리만 짝지어 낱말 차이를 칠한다.
    if (c.removed && chunks[i + 1]?.added) {
      raw.push(...pairRows(splitLines(c.value), splitLines(chunks[i + 1].value)))
      i++
      continue
    }
    for (const t of splitLines(c.value)) raw.push({ kind: c.added ? 'add' : 'del', text: t })
  }
  // 바뀐 줄 근처가 아닌 같은 줄은 접는다.
  const near = raw.map((_, i) => raw.slice(Math.max(0, i - CONTEXT), i + CONTEXT + 1).some((r) => r.kind !== 'same'))
  const out: Row[] = []
  let hidden = 0
  raw.forEach((r, i) => {
    if (r.kind === 'same' && !near[i]) {
      hidden++
      return
    }
    if (hidden) out.push({ kind: 'gap', count: hidden })
    hidden = 0
    out.push(r)
  })
  if (hidden) out.push({ kind: 'gap', count: hidden })
  return out
}
