import { Fragment, useMemo, useState } from 'react'
import { AnchorPopover } from '@/components/Popover'
import { Input } from '@/components/ui/input'
import { useElementSave } from '@/components/useElementSave'
import { useSaveSettings, useSettings } from '@/lib/api'
import { cn } from '@/lib/utils'

const HEAD = /^\[([^\]\n]+)\]\s?([\s\S]*)$/
const DEFAULT_COLOR = '#000000'
const MAX_TAG = 30

function parseLine(line: string): { tag: string | null; body: string } {
  const m = HEAD.exec(line)
  return m ? { tag: m[1], body: m[2] } : { tag: null, body: line }
}

function badName(name: string) {
  if (!name) return '태그 이름을 적어 주세요'
  if (/[[\]\r\n]/.test(name)) return '[ ] 와 줄바꿈은 쓸 수 없습니다'
  if (name.length > MAX_TAG) return `${MAX_TAG}자 이하로 적어 주세요`
  return ''
}

/**
 * 날짜별 일지 보기 모드 본문. 문단(줄)마다 왼쪽에 `[태그]` 칩, 오른쪽에 내용을 두고
 * 칩을 눌러 태그를 바꾸거나 없앤다. 고르면 그 줄의 머리만 바꾼 전체 글을 바로 저장한다.
 */
export function JournalDayText({
  text,
  elKey,
  hash,
  week,
}: {
  text: string
  elKey: string
  hash: string
  /** 요소가 들어 있는 보육 일지 주(YYYY-Www) */
  week: string
}) {
  const save = useElementSave('journal', week)
  const settings = useSettings()
  const saveSettings = useSaveSettings()
  const colors = settings.data?.tag_colors
  const lines = useMemo(() => text.split('\n'), [text])
  const [open, setOpen] = useState<{ index: number; anchor: HTMLElement } | null>(null)
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const names = useMemo(() => {
    const set = new Set<string>(Object.keys(colors ?? {}))
    for (const l of lines) {
      const t = parseLine(l).tag
      if (t) set.add(t)
    }
    return [...set].sort((a, b) => a.localeCompare(b, 'ko'))
  }, [colors, lines])

  const colorOf = (name: string) => colors?.[name] ?? DEFAULT_COLOR

  function close() {
    setOpen(null)
    setQuery('')
  }

  async function apply(index: number, name: string | null) {
    const { tag, body } = parseLine(lines[index])
    if (name === tag) {
      close()
      return
    }
    if (name !== null) {
      const bad = badName(name)
      if (bad) {
        setError(bad)
        return
      }
    }
    const next = [...lines]
    next[index] = name ? `[${name}] ${body}` : body
    setBusy(true)
    setError('')
    try {
      await save.mutateAsync({ key: elKey, text: next.join('\n'), baseHash: hash })
      close()
      if (name && colors && !(name in colors)) {
        try {
          await saveSettings.mutateAsync({ tag_colors: { ...colors, [name]: DEFAULT_COLOR } })
        } catch {
          setError('글은 저장했지만 태그를 설정에 더하지 못했습니다')
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장하지 못했습니다')
    } finally {
      setBusy(false)
    }
  }

  const q = query.trim()
  const shown = names.filter((n) => n.includes(q))
  const current = open ? parseLine(lines[open.index]).tag : null

  return (
    <div className="max-w-[44em]">
      <div className="grid grid-cols-[fit-content(10rem)_minmax(0,1fr)] items-start gap-x-3 text-sm leading-[1.8]">
        {lines.map((line, i) => {
          if (!line.trim()) return <div key={i} className="col-span-2 h-2" />
          const { tag, body } = parseLine(line)
          return (
            <Fragment key={i}>
              <div className="min-w-0 pt-[3px]">
                <button
                  type="button"
                  disabled={busy}
                  onClick={(e) => {
                    setError('')
                    setOpen({ index: i, anchor: e.currentTarget })
                  }}
                  aria-haspopup="dialog"
                  aria-label={tag ? `태그 ${tag} 바꾸기` : '태그 붙이기'}
                  className={cn(
                    'inline-flex min-h-[22px] max-w-full items-start gap-1.5 rounded-sm px-1.5 py-[3px] text-left text-[12px] leading-4 transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none',
                    tag
                      ? 'bg-muted text-foreground hover:bg-accent'
                      : 'text-muted-foreground/60 hover:bg-accent hover:text-muted-foreground',
                  )}
                >
                  {tag ? (
                    <>
                      <span aria-hidden className="mt-[4px] size-2 shrink-0 rounded-full" style={{ background: colorOf(tag) }} />
                      <span className="min-w-0 break-keep whitespace-normal [overflow-wrap:anywhere]">{tag}</span>
                    </>
                  ) : (
                    '없음'
                  )}
                </button>
              </div>
              <p className="min-w-0 whitespace-pre-wrap">{body}</p>
            </Fragment>
          )
        })}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-xs text-destructive">
          {error}
        </p>
      )}
      {open && (
        <AnchorPopover anchor={open.anchor} onClose={close} label="태그 고르기">
          <div className="grid w-[240px] gap-2">
            <Input
              autoFocus
              aria-label="태그 이름"
              placeholder="태그 찾기 또는 새로 만들기"
              value={query}
              maxLength={MAX_TAG}
              disabled={busy}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.key !== 'Enter') return
                e.preventDefault()
                void apply(open.index, q)
              }}
            />
            {error && (
              <p role="alert" className="text-xs text-destructive">
                {error}
              </p>
            )}
            <ul className="-mx-1 grid max-h-[220px] overflow-y-auto">
              {shown.map((n) => (
                <li key={n}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void apply(open.index, n)}
                    className={cn(
                      'flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px] hover:bg-accent focus-visible:bg-accent focus-visible:outline-none',
                      n === current && 'font-semibold',
                    )}
                  >
                    <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: colorOf(n) }} />
                    <span className="truncate">{n}</span>
                  </button>
                </li>
              ))}
              {q && !names.includes(q) && (
                <li className="px-2 py-1 text-xs text-muted-foreground">Enter로 새 태그 “{q}” 만들기</li>
              )}
              {current && (
                <li className="mt-1 border-t border-border pt-1">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void apply(open.index, null)}
                    className="w-full rounded-md px-2 py-1 text-left text-[13px] text-muted-foreground hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                  >
                    태그 없애기
                  </button>
                </li>
              )}
            </ul>
          </div>
        </AnchorPopover>
      )}
    </div>
  )
}
