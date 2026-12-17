import { Fragment, useState } from 'react'
import { AlertCircle, Check, ChevronRight, FileText, Loader2, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { HangulExportButton } from '@/components/HangulExportButton'
import { dateTime } from '@/lib/date'
import type { ChatLink, ChatStreamError, ChatToolLive, ChatToolSaved } from '@/lib/api'
import { cn } from '@/lib/utils'

/** **굵게** 만 처리 */
function Inline({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*\n]+\*\*)/g)
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') && p.length > 4 ? (
          <strong key={i} className="font-semibold">
            {p.slice(2, -2)}
          </strong>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  )
}

/** 줄바꿈을 살리고 **굵게**, "- " 목록만 간단히 그린다 */
export function RichText({ text }: { text: string }) {
  const lines = text.split('\n')
  return (
    <div className="text-sm leading-relaxed">
      {lines.map((ln, i) => {
        const m = /^\s*[-*] (.*)$/.exec(ln)
        if (m)
          return (
            <div key={i} className="flex gap-2 pl-1">
              <span aria-hidden className="text-muted-foreground">
                •
              </span>
              <span className="min-w-0 flex-1">
                <Inline text={m[1]} />
              </span>
            </div>
          )
        if (!ln.trim()) return <div key={i} className="h-2" />
        return (
          <div key={i}>
            <Inline text={ln} />
          </div>
        )
      })}
    </div>
  )
}

export interface ToolView {
  key: string
  label: string
  input: Record<string, unknown>
  status: 'running' | 'ok' | 'error'
  error?: string
}

export const savedTools = (t: ChatToolSaved[]): ToolView[] =>
  t.map((x, i) => ({ key: `${i}`, label: x.label || x.name, input: x.input, status: x.ok ? 'ok' : 'error' }))

export const liveTools = (t: ChatToolLive[]): ToolView[] =>
  t.map((x) => ({ key: x.id, label: x.label || x.name, input: x.input, status: x.status, error: x.error }))

function ToolLine({ t }: { t: ToolView }) {
  const [open, setOpen] = useState(false)
  const hasInput = t.input && Object.keys(t.input).length > 0
  return (
    <li className="text-[13px] text-muted-foreground">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex items-center gap-1.5 rounded px-1 py-0.5 text-left transition-colors hover:text-foreground"
      >
        {t.status === 'running' ? (
          <Loader2 className="size-3.5 animate-spin" aria-hidden />
        ) : t.status === 'ok' ? (
          <Check className="size-3.5 text-emerald-600" aria-hidden />
        ) : (
          <X className="size-3.5 text-destructive" aria-hidden />
        )}
        <span className={cn(t.status === 'error' && 'text-destructive')}>{t.label}</span>
        <ChevronRight className={cn('size-3 transition-transform', open && 'rotate-90')} aria-hidden />
      </button>
      {open && (
        <div className="mt-1 ml-5">
          {hasInput ? (
            <pre className="overflow-x-auto rounded-md bg-muted px-3 py-2 font-mono text-xs">
              {JSON.stringify(t.input, null, 2)}
            </pre>
          ) : (
            <span className="text-xs">입력 없음</span>
          )}
          {t.error && <p className="mt-1 text-xs text-destructive">{t.error}</p>}
        </div>
      )}
    </li>
  )
}

export function ToolLines({ tools }: { tools: ToolView[] }) {
  if (tools.length === 0) return null
  return (
    <ul className="mb-2 flex flex-col gap-0.5">
      {tools.map((t) => (
        <ToolLine key={t.key} t={t} />
      ))}
    </ul>
  )
}

/** 같은 path는 하나만(뒤의 같은 path link에 hangul이 있으면 그것을 이어받는다) */
export function LinkButtons({ links }: { links: ChatLink[] }) {
  const byPath = new Map<string, ChatLink>()
  for (const l of links) {
    const first = byPath.get(l.path)
    if (!first) byPath.set(l.path, l)
    else if (!first.hangul && l.hangul) byPath.set(l.path, { ...first, hangul: l.hangul, file: l.file })
  }
  const uniq = [...byPath.values()]
  if (uniq.length === 0) return null
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {uniq.map((l) => (
        <Fragment key={l.path}>
          <Link
            to={l.path}
            className="inline-flex h-8 items-center gap-1 rounded-md border border-input bg-background px-3 text-[13px] font-medium transition-colors hover:bg-accent"
          >
            {l.label}
            <ChevronRight className="size-3.5" aria-hidden />
          </Link>
          {l.hangul && <HangulExportButton url={l.hangul} fallbackName={l.file || '알림장.hwpx'} label={l.file || undefined} />}
        </Fragment>
      ))}
    </div>
  )
}

export function ErrorBox({ error }: { error: ChatStreamError }) {
  return (
    <div role="alert" className="mt-2 flex gap-2 text-sm text-destructive">
      <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div>
        <p>{error.error}</p>
        {error.reset_at && (
          <p className="text-xs">{dateTime(error.reset_at, true)}에 다시 쓸 수 있습니다.</p>
        )}
      </div>
    </div>
  )
}

/** 백엔드가 사용자 메시지 끝에 붙이는 "[첨부 파일]" 줄을 글과 파일 이름으로 나눈다. */
export function splitAttachments(content: string): { text: string; files: string[] } {
  const i = content.lastIndexOf('[첨부 파일]\n')
  if (i < 0) return { text: content, files: [] }
  const files = content
    .slice(i)
    .split('\n')
    .slice(1)
    .map((l) => l.match(/^- (.+?): .+$/)?.[1])
    .filter((n): n is string => !!n)
  return { text: content.slice(0, i).trimEnd(), files }
}

export const FILES_ONLY_TEXT = '첨부한 파일을 읽어 주세요.'

export function AttachedNames({ files }: { files: string[] }) {
  if (!files.length) return null
  return (
    <ul className="mb-1.5 flex flex-wrap justify-end gap-1.5" aria-label="첨부 파일">
      {files.map((n, i) => (
        <li key={i} className="flex items-center gap-1 rounded-md border bg-background/70 px-2 py-0.5 text-xs">
          <FileText className="size-3.5 shrink-0" aria-hidden />
          <span className="truncate">{n}</span>
        </li>
      ))}
    </ul>
  )
}
