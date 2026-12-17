import { useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ChildGroups } from '@/components/ChildGroups'
import { SearchBox, SearchResults, useDebounced, ViewToggle } from '@/components/SearchParts'
import { Button } from '@/components/ui/button'
import { ErrorText } from '@/components/ui/dialog'
import { todayStr } from '@/features/children/util'
import { useDocList, useDocSearch, type DocListItem } from '@/lib/api'
import { addMonths, monthGrid, shortDate } from '@/lib/date'
import { cn } from '@/lib/utils'

type View = 'date' | 'child'

/** 알림장 전체 목록: 검색 + 날짜별(달력·목록) / 아이별 */
export function NoticeList() {
  const [view, setView] = useState<View>('date')
  const [text, setText] = useState('')
  const q = useDebounced(text)
  const search = useDocSearch({ q, type: 'notice' })
  const searching = text.trim().length > 0

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-8">
      <h1 className="text-xl font-semibold tracking-tight">알림장 전체 목록</h1>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <SearchBox value={text} onChange={setText} placeholder="알림장 글에서 찾기" />
        <ViewToggle
          label="보기 바꾸기"
          value={view}
          onChange={setView}
          options={[
            { value: 'date', label: '날짜별' },
            { value: 'child', label: '아이별' },
          ]}
        />
      </div>

      {searching ? (
        <SearchResults
          hits={search.data}
          pending={q.trim() !== text.trim() || search.isFetching}
          error={search.error}
          elementLabel={(h) => h.key.replace(/^알림장:\s*/, '')}
        />
      ) : view === 'date' ? (
        <ByDate />
      ) : (
        <ChildGroups type="notice" empty="아이별로 묶을 알림장이 아직 없습니다." />
      )}
    </div>
  )
}

function ByDate() {
  // ?month=YYYY-MM 로 들어오면 그 달을 연다(알림장 화면의 날짜 제목에서 오는 길)
  const [params] = useSearchParams()
  const asked = params.get('month')
  const [month, setMonth] = useState(asked && /^\d{4}-\d{2}$/.test(asked) ? asked : todayStr().slice(0, 7))
  const list = useDocList('notice')
  const byDate = useMemo(() => new Map((list.data ?? []).map((d) => [d.period, d])), [list.data])
  const inMonth = (list.data ?? []).filter((d) => d.period.startsWith(month))

  return (
    <div className="mt-6">
      {list.isError && <ErrorText>{list.error.message}</ErrorText>}
      <Calendar month={month} setMonth={setMonth} byDate={byDate} />
      <ul className="mt-6 divide-y divide-border rounded-lg border border-border" aria-label={`${month} 알림장`}>
        {inMonth.length === 0 && <li className="px-4 py-3 text-sm text-muted-foreground">이 달에는 알림장이 없습니다.</li>}
        {inMonth.map((d) => (
          <li key={d.period}>
            <Link
              to={`/notice/${d.period}`}
              className={cn('flex items-baseline gap-3 px-4 py-2.5 transition-colors hover:bg-accent/50', d.holiday && 'opacity-60')}
            >
              <span className="w-28 shrink-0 text-sm font-medium">{d.label || shortDate(d.period)}</span>
              {d.holiday ? (
                <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">쉬는 날 · {d.holiday}</span>
              ) : (
                <span className="min-w-0 truncate text-[13px] text-muted-foreground">{d.preview}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

const HEAD = ['월', '화', '수', '목', '금', '토', '일']

function Calendar({
  month,
  setMonth,
  byDate,
}: {
  month: string
  setMonth: (m: string) => void
  byDate: Map<string, DocListItem>
}) {
  const navigate = useNavigate()
  const today = todayStr()
  const [y, m] = month.split('-').map(Number)
  return (
    <section aria-label="달력">
      <div className="flex items-center gap-1">
        <Button size="sm" variant="ghost" aria-label="앞달" onClick={() => setMonth(addMonths(month, -1))}>
          <ChevronLeft className="size-4" aria-hidden />
        </Button>
        <h2 className="w-28 text-center text-sm font-semibold">
          {y}년 {m}월
        </h2>
        <Button size="sm" variant="ghost" aria-label="다음 달" onClick={() => setMonth(addMonths(month, 1))}>
          <ChevronRight className="size-4" aria-hidden />
        </Button>
        <Button size="sm" variant="outline" className="ml-2" disabled={month === today.slice(0, 7)} onClick={() => setMonth(today.slice(0, 7))}>
          이번 달
        </Button>
      </div>
      <div className="mt-2 grid grid-cols-7 gap-1 text-center">
        {HEAD.map((h, i) => (
          <div key={h} className={cn('py-1 text-xs text-muted-foreground', i >= 5 && 'opacity-60')}>
            {h}
          </div>
        ))}
        {monthGrid(month).map((date, i) => {
          if (!date) return <div key={`b${i}`} />
          const doc = byDate.get(date)
          const weekend = i % 7 >= 5
          return (
            <button
              key={date}
              type="button"
              onClick={() => navigate(`/notice/${date}`)}
              aria-label={`${shortDate(date)}${doc ? (doc.holiday ? ' 쉬는 날' : ' 알림장 있음') : ''}`}
              className={cn(
                'flex h-11 flex-col items-center justify-center rounded-md border border-transparent text-sm transition-colors hover:bg-accent',
                date === today && 'border-border font-semibold',
                doc?.holiday && 'bg-muted opacity-50',
                !doc && 'text-muted-foreground',
                weekend && !doc && 'opacity-50',
              )}
            >
              {Number(date.slice(8))}
              <span
                aria-hidden
                className={cn('mt-0.5 size-1 rounded-full', doc && !doc.holiday ? 'bg-kind-notice' : 'bg-transparent')}
              />
            </button>
          )
        })}
      </div>
    </section>
  )
}
