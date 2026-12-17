import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Input } from '@/components/ui/input'
import { ErrorText } from '@/components/ui/dialog'
import type { SearchHit } from '@/lib/api'
import { cn } from '@/lib/utils'

/** 입력이 멈추고 0.3초 뒤에 바뀌는 검색어 */
export function useDebounced(value: string, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export function SearchBox({
  value,
  onChange,
  placeholder,
}: {
  value: string
  onChange: (v: string) => void
  placeholder: string
}) {
  return (
    <div className="relative min-w-60 flex-1">
      <Search className="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label="검색"
        className="pl-8"
      />
    </div>
  )
}

/** 보기 바꾸기(두세 개 중 하나) */
export function ViewToggle<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-md border border-input p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'rounded px-3 py-1 text-[13px] transition-colors',
            value === o.value ? 'bg-accent font-medium' : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/** 발췌의 [맞은 곳]을 굵게 */
export function Snippet({ text }: { text: string }) {
  const m = /\[([^\]]*)\]/.exec(text)
  if (!m) return <>{text}</>
  return (
    <>
      {text.slice(0, m.index)}
      <strong className="font-semibold text-foreground">{m[1]}</strong>
      {text.slice(m.index + m[0].length)}
    </>
  )
}

export function SearchResults({
  hits,
  pending,
  error,
  elementLabel,
}: {
  hits: SearchHit[] | undefined
  pending: boolean
  error: Error | null
  /** 요소 키를 보일 글로 바꾼다(기본: 그대로) */
  elementLabel?: (h: SearchHit) => string
}) {
  if (pending) return <p className="mt-6 text-sm text-muted-foreground">찾는 중…</p>
  if (error) return <div className="mt-6"><ErrorText>{error.message}</ErrorText></div>
  if (!hits || hits.length === 0) return <p className="mt-6 text-sm text-muted-foreground">찾은 글이 없습니다.</p>
  return (
    <ul className="mt-4 divide-y divide-border rounded-lg border border-border" aria-label="검색 결과">
      {hits.map((h, i) => (
        <li key={`${h.path}-${i}`}>
          <Link to={h.path} className="block px-4 py-2.5 transition-colors hover:bg-accent/50">
            <div className="flex items-baseline gap-2 text-sm">
              <span className="font-medium">{h.label}</span>
              <span className="text-xs text-muted-foreground">{elementLabel ? elementLabel(h) : h.key}</span>
            </div>
            <p className="mt-0.5 text-[13px] leading-relaxed text-muted-foreground">
              <Snippet text={h.snippet} />
            </p>
          </Link>
        </li>
      ))}
    </ul>
  )
}
