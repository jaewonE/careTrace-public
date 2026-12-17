import { useEffect, useRef, useState } from 'react'
import { ArrowUp, FileText, Loader2, Paperclip, X } from 'lucide-react'
import { AutoTextarea } from '@/components/AutoTextarea'
import { VoiceButton } from '@/components/VoiceButton'
import { Button } from '@/components/ui/button'
import { useUploadChatFile } from '@/lib/api'
import { cn } from '@/lib/utils'

const MAX_BYTES = 50 * 1024 * 1024
const ACCEPT = '.hwp,.hwpx,.pdf,.docx,.xlsx,.xls,.txt,.md,.csv,.json,.png,.jpg,.jpeg,.webp,.heic'

interface Attachment {
  key: string
  name: string
  path?: string
  error?: string
}

function hasFiles(e: { dataTransfer: DataTransfer | null }) {
  return Array.from(e.dataTransfer?.types ?? []).includes('Files')
}

/**
 * 대화 입력칸. Enter 보내기, Shift+Enter 줄바꿈, 글자 조합 중에는 보내지 않는다.
 * 파일은 칸에 끌어다 놓거나 클립 단추로 고른다. 바로 자료 폴더에 올리고, 보낼 때 저장된 경로를 함께 넘긴다.
 * onSend가 false를 돌려주면(보내기 실패) 첨부를 그대로 둔다.
 */
export function ChatInput({
  value,
  onChange,
  onSend,
  disabled,
  busy,
  placeholder,
  minRows = 2,
  autoFocus,
}: {
  value: string
  onChange: (v: string) => void
  /** 받아쓴 글을 바로 보낼 때는 그 글을 넘긴다(칸이 아직 갱신되기 전이므로) */
  onSend: (text: string | undefined, files: string[]) => void | boolean | Promise<boolean | void>
  disabled?: boolean
  busy?: boolean
  placeholder?: string
  minRows?: number
  autoFocus?: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const upload = useUploadChatFile()
  const [items, setItems] = useState<Attachment[]>([])
  const [over, setOver] = useState(false)
  const [pageDrag, setPageDrag] = useState(false)
  const uploading = items.some((a) => !a.path && !a.error)
  const ready = items.filter((a) => a.path).map((a) => a.path as string)
  const canSend = !disabled && !busy && !uploading && (value.trim().length > 0 || ready.length > 0)

  // 파일을 창 어디에 떨어뜨려도 브라우저가 그 파일을 열지 않게 막고, 끌고 오는 동안 입력칸을 강조한다
  useEffect(() => {
    let depth = 0
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return
      depth += 1
      setPageDrag(true)
    }
    const leave = (e: DragEvent) => {
      if (!hasFiles(e)) return
      depth = Math.max(0, depth - 1)
      if (depth === 0) setPageDrag(false)
    }
    const overWin = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault()
    }
    const end = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault()
      depth = 0
      setPageDrag(false)
      setOver(false)
    }
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragleave', leave)
    window.addEventListener('dragover', overWin)
    window.addEventListener('drop', end)
    return () => {
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('dragover', overWin)
      window.removeEventListener('drop', end)
    }
  }, [])

  function add(files: File[]) {
    for (const f of files) {
      const key = `${f.name}-${f.size}-${Math.random().toString(36).slice(2)}`
      if (f.size > MAX_BYTES) {
        setItems((v) => [...v, { key, name: f.name, error: '50MB까지 올릴 수 있습니다' }])
        continue
      }
      setItems((v) => [...v, { key, name: f.name }])
      upload
        .mutateAsync(f)
        .then((r) => setItems((v) => v.map((a) => (a.key === key ? { ...a, path: r.path } : a))))
        .catch((e) =>
          setItems((v) =>
            v.map((a) => (a.key === key ? { ...a, error: e instanceof Error ? e.message : '올리지 못했습니다' } : a)),
          ),
        )
    }
  }

  async function send(text?: string) {
    const ok = await onSend(text, ready)
    if (ok !== false) setItems([])
  }

  return (
    <div
      className={cn(
        'rounded-xl border border-input bg-background p-2 shadow-sm focus-within:ring-2 focus-within:ring-ring',
        pageDrag && !disabled && 'border-dashed border-primary/60 bg-primary/5',
        over && !disabled && 'border-primary bg-primary/10',
      )}
      onDragOver={(e) => {
        if (!hasFiles(e) || disabled) return
        e.preventDefault()
        e.dataTransfer.dropEffect = 'copy'
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!hasFiles(e)) return
        e.preventDefault()
        setOver(false)
        setPageDrag(false)
        if (!disabled) add(Array.from(e.dataTransfer.files))
      }}
    >
      {items.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 px-1 pb-1.5" aria-label="첨부 파일">
          {items.map((a) => (
            <li
              key={a.key}
              title={a.error || a.name}
              className={cn(
                'flex max-w-full items-center gap-1.5 rounded-md border bg-muted/50 py-1 pr-1 pl-2 text-xs',
                a.error && 'border-destructive/50 text-destructive',
              )}
            >
              {!a.path && !a.error ? (
                <Loader2 className="size-3.5 shrink-0 animate-spin" aria-label="올리는 중" />
              ) : (
                <FileText className="size-3.5 shrink-0" aria-hidden />
              )}
              <span className="truncate">{a.name}</span>
              {a.error && <span className="shrink-0">· {a.error}</span>}
              <button
                type="button"
                className="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                aria-label={`${a.name} 빼기`}
                onClick={() => setItems((v) => v.filter((x) => x.key !== a.key))}
              >
                <X className="size-3" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <AutoTextarea
        ref={ref}
        value={value}
        minRows={minRows}
        autoFocus={autoFocus}
        disabled={disabled}
        placeholder={placeholder}
        aria-label="메시지"
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Enter' || e.shiftKey) return
          if (e.nativeEvent.isComposing || e.keyCode === 229) return
          e.preventDefault()
          if (canSend) void send()
        }}
        className="max-h-60 overflow-y-auto border-0 bg-transparent focus-visible:ring-0"
      />
      <div className="flex items-start justify-between gap-2 px-1 pt-1">
        <div className="flex items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={disabled}
            aria-label="파일 첨부"
            title="파일 첨부(끌어다 놓아도 됩니다)"
            onClick={() => fileRef.current?.click()}
          >
            <Paperclip className="size-3.5" aria-hidden />
          </Button>
          <input
            ref={fileRef}
            type="file"
            multiple
            accept={ACCEPT}
            className="hidden"
            onChange={(e) => {
              add(Array.from(e.target.files ?? []))
              e.target.value = ''
            }}
          />
          <VoiceButton
            disabled={disabled}
            onText={(t) => {
              // 칸이 비어 있었으면 받아쓴 글을 넣고 바로 보낸다(답을 만드는 중이면 글만 넣는다)
              if (!value.trim()) {
                onChange(t)
                if (!disabled && !busy && !uploading) {
                  void send(t)
                  return
                }
              } else onChange(value + (value && !/\s$/.test(value) ? ' ' : '') + t)
              requestAnimationFrame(() => {
                const el = ref.current
                if (el) {
                  el.focus()
                  el.setSelectionRange(el.value.length, el.value.length)
                }
              })
            }}
          />
        </div>
        <Button size="sm" onClick={() => void send()} disabled={!canSend} aria-label="보내기">
          <ArrowUp className="size-3.5" aria-hidden />
          {busy ? '보내는 중' : uploading ? '올리는 중' : '보내기'}
        </Button>
      </div>
    </div>
  )
}
