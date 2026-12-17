import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SearchBox, SearchResults, useDebounced } from '@/components/SearchParts'
import { ErrorText } from '@/components/ui/dialog'
import { useDocSearch } from '@/lib/api'
import { useWeekItems } from './weeks'

/** 보육일지 전체 목록: 내용 검색 + 주 목록 */
export function JournalList() {
  const [text, setText] = useState('')
  const q = useDebounced(text)
  const search = useDocSearch({ q, kind: 'journal_day,week_part' })
  const searching = text.trim().length > 0
  const weeks = useWeekItems()

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-8">
      <h1 className="text-xl font-semibold tracking-tight">보육 일지 전체 목록</h1>
      <div className="mt-4">
        <SearchBox value={text} onChange={setText} placeholder="일지 글에서 찾기" />
      </div>

      {searching ? (
        <SearchResults hits={search.data} pending={q.trim() !== text.trim() || search.isFetching} error={search.error} />
      ) : (
        <>
          {weeks.error && <div className="mt-6"><ErrorText>{weeks.error.message}</ErrorText></div>}
          {weeks.items.length === 0 && !weeks.isPending && (
            <p className="mt-6 text-sm text-muted-foreground">아직 보육 일지가 없습니다.</p>
          )}
          <ul className="mt-6 divide-y divide-border rounded-lg border border-border" aria-label="주 목록">
            {weeks.items.map((w) => (
              <li key={w.week}>
                <Link to={`/journal/${w.week}`} className="block px-4 py-2.5 transition-colors hover:bg-accent/50">
                  <div className="flex items-baseline gap-3">
                    <span className="text-sm font-medium">{w.label}</span>
                    {w.hasJournal ? (
                      <span className="text-xs text-muted-foreground">v{w.version}</span>
                    ) : (
                      <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                        주간 일지 없음{w.noticeDays > 0 && ` · 알림장 ${w.noticeDays}일`}
                      </span>
                    )}
                  </div>
                  {w.preview && <p className="mt-0.5 truncate text-[13px] text-muted-foreground">{w.preview}</p>}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
