import { useEffect, useState, type ReactNode } from 'react'
import { History, RefreshCw } from 'lucide-react'
import { AutoTextarea } from '@/components/AutoTextarea'
import { Button } from '@/components/ui/button'
import { GenText } from '@/components/GenText'
import { ItemHeader } from '@/components/ItemHeader'
import type { MenuItem } from '@/components/MoreMenu'
import { ApiError, type LastVersion } from '@/lib/api'

export type CardKind = 'notice' | 'journal' | 'observation' | 'input'

interface Conflict {
  text: string
  hash: string | null
}

/**
 * 문서 요소 하나(알림장·일지·관찰일지 공통). 보기 ↔ 고치기, 저장은 바로 파일에 반영된다.
 * onSave가 409(ApiError, body.current_text·current_hash)로 실패하면 카드 안에서 충돌을 풀게 한다.
 */
export function ElementCard({
  title,
  text,
  hash,
  edited,
  lastVersion,
  onOpenVersions,
  onSave,
  onRegenerate,
  regenerateLabel = '다시 만들기',
  regenerateDisabled,
  anchorId,
  actions,
  menuItems = [],
  renderText,
  copyText,
}: {
  title: ReactNode
  /** 호환용. 색 막대를 없애서 화면에는 쓰이지 않는다 */
  kind?: CardKind
  text: string
  hash: string
  edited?: boolean
  /** 이 요소가 마지막으로 바뀐 버전. 입력 요소 등은 null/undefined(안 보임) */
  lastVersion?: LastVersion | null
  /** 주어지면 버전 표시를 눌러 문서의 버전 패널을 연다. 없으면 표시만 */
  onOpenVersions?: () => void
  onSave: (text: string, baseHash: string) => Promise<unknown>
  onRegenerate?: () => void
  regenerateLabel?: string
  regenerateDisabled?: boolean
  anchorId?: string
  /** 아이콘 버튼 앞에 놓을 것 */
  actions?: ReactNode
  /** ⋯ 메뉴 끝에 덧붙일 항목 */
  menuItems?: MenuItem[]
  /** 보기 모드의 본문을 직접 그린다(기본은 평문). 고치기는 그대로 `text` 전체를 고친다 */
  renderText?: (text: string) => ReactNode
  /** 복사 단추가 복사할 글(기본은 `text`) */
  copyText?: string
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(text)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState<Conflict | null>(null)
  const [showCurrent, setShowCurrent] = useState(false)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(t)
  }, [copied])

  function startEdit() {
    setDraft(text)
    setError('')
    setConflict(null)
    setEditing(true)
  }
  function leave() {
    setEditing(false)
    setConflict(null)
    setShowCurrent(false)
    setError('')
  }

  async function save(baseHash: string) {
    setSaving(true)
    setError('')
    try {
      await onSave(draft, baseHash)
      leave()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && typeof e.body.current_hash === 'string') {
        setConflict({ text: String(e.body.current_text ?? ''), hash: e.body.current_hash })
      } else {
        setError(e instanceof Error ? e.message : '저장하지 못했습니다')
      }
    } finally {
      setSaving(false)
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(copyText ?? text)
      setCopied(true)
    } catch {
      setError('복사하지 못했습니다')
    }
  }

  const menu: MenuItem[] = [
    ...(onRegenerate ? [{ label: regenerateLabel, onSelect: onRegenerate, disabled: regenerateDisabled, icon: <RefreshCw className="size-3.5" aria-hidden /> }] : []),
    ...(onOpenVersions ? [{ label: '버전 기록 열기', onSelect: onOpenVersions, icon: <History className="size-3.5" aria-hidden /> }] : []),
    ...menuItems,
  ]

  return (
    <article id={anchorId} className="scroll-mt-6">
      <ItemHeader
        title={title}
        edited={edited}
        lastVersion={lastVersion}
        onOpenVersions={onOpenVersions}
        extra={actions}
        onEdit={startEdit}
        onCopy={copy}
        copied={copied}
        menu={menu}
        hideActions={editing}
      />

      {editing ? (
        <div>
          <AutoTextarea
            gen
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            aria-label="글 고치기"
            autoFocus
            disabled={saving}
          />
          {conflict ? (
            <div role="alert" className="mt-3 rounded-md border border-border bg-muted/50 p-3 text-sm">
              <p className="font-medium">다른 곳에서 먼저 고쳤습니다</p>
              <p className="mt-0.5 text-xs text-muted-foreground">내 글로 덮어쓰면 지금 글은 버전 기록에 남습니다.</p>
              {showCurrent && (
                <p className="mt-2 rounded border border-border bg-background p-2 text-sm leading-relaxed whitespace-pre-wrap">
                  {conflict.text}
                </p>
              )}
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setShowCurrent((v) => !v)}>
                  {showCurrent ? '지금 글 숨기기' : '지금 글 보기'}
                </Button>
                <Button size="sm" disabled={saving} onClick={() => save(conflict.hash ?? '')}>
                  내 글로 덮어쓰기
                </Button>
                <Button size="sm" variant="outline" onClick={leave}>
                  지금 글 받기
                </Button>
              </div>
            </div>
          ) : (
            <>
              {error && (
                <p role="alert" className="mt-2 text-sm text-destructive">
                  {error}
                </p>
              )}
              <div className="mt-3 flex gap-2">
                <Button size="sm" disabled={saving} onClick={() => save(hash)}>
                  저장
                </Button>
                <Button size="sm" variant="ghost" disabled={saving} onClick={leave}>
                  취소
                </Button>
              </div>
            </>
          )}
        </div>
      ) : (
        <>
          {renderText && text ? renderText(text) : <GenText>{text || <span className="text-muted-foreground">비어 있습니다</span>}</GenText>}
          {error && (
            <p role="alert" className="mt-2 text-sm text-destructive">
              {error}
            </p>
          )}
        </>
      )}
    </article>
  )
}
