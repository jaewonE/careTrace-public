import { useEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import hangulIcon from '@/assets/hangul.svg'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { useToast } from '@/components/ui/toast'
import { api, ApiError } from '@/lib/api'
import { requestHangul, saveWithPicker, type Choice, type Mismatch } from '@/lib/hangulExport'
import { cn } from '@/lib/utils'

const CLASS =
  'inline-flex h-8 items-center gap-1.5 rounded-md border border-input bg-background px-3 text-[13px] font-medium transition-colors hover:bg-accent disabled:opacity-60'

function openFolder(onError: (message: string) => void, path?: string) {
  api.post('/api/admin/open-folder', { which: 'hangul', ...(path ? { path } : {}) }).catch((e: Error) => onError(e.message))
}

/**
 * "한글로 내보내기" 단추. `url`로 POST해 한글 파일(보육 일지 .hwpx, 관찰 일지 .zip)을 받아 저장한다.
 * 문서에 적힌 값과 지금 값이 다르면(409) 값마다 어느 쪽을 쓸지 묻고 다시 보낸다.
 */
export function HangulExportButton({
  url,
  fallbackName,
  childIds,
  label = '한글로 내보내기',
  allItem,
}: {
  url: string
  fallbackName: string
  /** 내보낼 아이 번호들(관찰 일지). 비우면 서버가 내보낼 수 있는 아이 모두 */
  childIds?: number[]
  /** 주 동작 단추 글자 */
  label?: string
  /** 주면 오른쪽에 화살표 단추가 붙고, 눌러 나오는 메뉴에 이 글자의 항목(childIds 없이 모두 내보내기)이 생긴다 */
  allItem?: string
}) {
  const toast = useToast()
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [mismatches, setMismatches] = useState<Mismatch[] | null>(null)
  const [picks, setPicks] = useState<Record<string, Choice>>({})
  const [error, setError] = useState('')
  const [menu, setMenu] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const arrow = useRef<HTMLButtonElement>(null)
  // 값이 다르다고 물은 뒤 다시 보낼 때도 같은 대상 아이들로 보내려고 마지막 대상을 기억한다
  const target = useRef<number[] | undefined>(childIds)

  useEffect(() => {
    if (!menu) return
    function onDown(e: MouseEvent) {
      if (root.current && !root.current.contains(e.target as Node)) setMenu(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [menu])

  async function run(choices?: Record<string, Choice>, ids?: number[]) {
    if (!choices) target.current = ids
    const childIds = target.current
    setBusy(true)
    setError('')
    try {
      const r = await requestHangul(
        url,
        {
          ...(childIds?.length ? { children: childIds } : {}),
          ...(choices ? { choices } : {}),
        },
        fallbackName,
      )
      setMismatches(null)
      const lines: string[] = []
      let action: { label: string; onClick: () => void } | undefined
      if (r.ask) {
        // 서버는 기본 경로에 두지 않았다. 사용자가 저장 위치를 고른다.
        const saved = await saveWithPicker(r.blob, r.filename)
        if (!saved.saved) return
        lines.push(`${r.filename}을(를) 저장했습니다.`)
        if (saved.path) {
          lines.push(saved.path)
          const p = saved.path
          const reveal = (window as any).caretraceShell?.reveal as undefined | ((p: string) => Promise<void>)
          action = {
            label: '폴더 열기',
            onClick: () => (reveal ? void reveal(p) : openFolder((m) => toast(m, 'error'), p)),
          }
        }
      } else {
        // 서버가 이미 기본 경로에 저장했다. 브라우저 내려받기는 하지 않는다.
        lines.push(r.count === null ? '한글 파일을 저장했습니다.' : `관찰 일지 ${r.count}개를 저장했습니다.`)
        if (r.savedPath) lines.push(r.savedPath)
        action = { label: '폴더 열기', onClick: () => openFolder((m) => toast(m, 'error'), r.savedPath) }
      }
      if (r.skipped.length) lines.push(`건너뜀: ${r.skipped.map((s) => `${s.name}(${s.reason})`).join(', ')}`)
      lines.push(...r.notes)
      toast(lines.join('\n'), 'info', action)
      void qc.invalidateQueries({ queryKey: ['doc'] })
      void qc.invalidateQueries({ queryKey: ['week'] })
      void qc.invalidateQueries({ queryKey: ['obsmonth'] })
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && Array.isArray(e.body.mismatches)) {
        const list = e.body.mismatches as Mismatch[]
        setPicks(Object.fromEntries(list.map((m) => [m.id, 'current' as Choice])))
        setMismatches(list)
      } else if (mismatches) {
        setError((e as Error).message)
      } else {
        toast((e as Error).message, 'error')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div
        ref={root}
        className="relative inline-flex"
        onKeyDown={(e) => {
          if (e.key !== 'Escape' || !menu) return
          e.stopPropagation()
          setMenu(false)
          arrow.current?.focus()
        }}
      >
        <button
          type="button"
          disabled={busy}
          onClick={() => void run(undefined, childIds)}
          className={cn(CLASS, allItem && 'rounded-r-none border-r-0')}
        >
          <img src={hangulIcon} alt="" width={16} height={16} className="size-4" aria-hidden />
          {busy && !mismatches ? '내보내는 중…' : label}
        </button>
        {allItem && (
          <>
            <button
              ref={arrow}
              type="button"
              disabled={busy}
              aria-label="내보내기 더 보기"
              title="내보내기 더 보기"
              aria-haspopup="menu"
              aria-expanded={menu}
              onClick={() => setMenu((v) => !v)}
              className={cn(CLASS, 'rounded-l-none border-l border-l-border px-1.5')}
            >
              <ChevronDown className="size-4" aria-hidden />
            </button>
            {menu && (
              <div
                role="menu"
                className="absolute top-full right-0 z-50 mt-1 w-max rounded-lg border border-border bg-background p-1 shadow-[0_4px_16px_rgba(0,0,0,.08)]"
              >
                <button
                  type="button"
                  role="menuitem"
                  autoFocus
                  onClick={() => {
                    setMenu(false)
                    void run(undefined, undefined)
                  }}
                  className="flex w-full items-center gap-1.5 rounded-sm px-2 py-1.5 text-left text-[13px] leading-5 font-medium whitespace-nowrap transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                >
                  <img src={hangulIcon} alt="" width={16} height={16} className="size-4" aria-hidden />
                  {allItem}
                </button>
              </div>
            )}
          </>
        )}
      </div>
      <Dialog
        open={mismatches !== null}
        onClose={() => !busy && setMismatches(null)}
        title="문서의 값과 지금 값이 다릅니다"
        description="이전에 내보낼 때 문서에 적어 둔 값과 지금 값이 다른 곳입니다. 값마다 쓸 쪽을 고르세요."
        className="w-[34rem]"
      >
        <div className="grid gap-4">
          {(mismatches ?? []).map((m) => (
            <fieldset key={m.id} className="grid gap-1.5 text-sm">
              <legend className="mb-1 font-medium">{m.label}</legend>
              {(['current', 'document'] as const).map((choice) => (
                <label
                  key={choice}
                  className={cn(
                    'flex cursor-pointer items-start gap-2 rounded-md border border-border px-3 py-2',
                    picks[m.id] === choice && 'border-foreground/40 bg-accent',
                  )}
                >
                  <input
                    type="radio"
                    name={`mismatch-${m.id}`}
                    className="mt-1"
                    checked={picks[m.id] === choice}
                    onChange={() => setPicks({ ...picks, [m.id]: choice })}
                  />
                  <span className="min-w-0">
                    <span className="text-xs text-muted-foreground">{choice === 'current' ? '지금 값' : '문서 값'}</span>
                    <span className="block whitespace-pre-wrap break-words">
                      {(choice === 'current' ? m.current : m.document) || '(없음)'}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        <ErrorText>{error}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" disabled={busy} onClick={() => setMismatches(null)}>
            취소
          </Button>
          <Button size="sm" disabled={busy} onClick={() => void run(picks)}>
            {busy ? '내보내는 중…' : '이대로 내보내기'}
          </Button>
        </div>
      </Dialog>
    </>
  )
}
