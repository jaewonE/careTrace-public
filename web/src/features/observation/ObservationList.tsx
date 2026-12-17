import { Link, useSearchParams } from 'react-router-dom'
import { ChildGroups } from '@/components/ChildGroups'
import { ViewToggle } from '@/components/SearchParts'
import { ErrorText } from '@/components/ui/dialog'
import { useDocList } from '@/lib/api'

type View = 'child' | 'month'

/** 관찰일지 전체 목록: 아이별(아이 → 달) / 달별 */
export function ObservationList() {
  // ?view=month 로 들어오면 달별 보기로 연다(관찰 일지 화면 제목에서 오는 길)
  const [params, setParams] = useSearchParams()
  const view: View = params.get('view') === 'month' ? 'month' : 'child'
  const setView = (v: View) => setParams(v === 'month' ? { view: 'month' } : {}, { replace: true })
  return (
    <div className="mx-auto max-w-[1152px] px-10 py-8">
      <h1 className="text-xl font-semibold tracking-tight">관찰 일지 전체 목록</h1>
      <div className="mt-4">
        <ViewToggle
          label="보기 바꾸기"
          value={view}
          onChange={setView}
          options={[
            { value: 'child', label: '아이별' },
            { value: 'month', label: '달별' },
          ]}
        />
      </div>
      {view === 'child' ? <ChildGroups type="observation" empty="아이별로 묶을 관찰일지가 아직 없습니다." /> : <ByMonth />}
    </div>
  )
}

function ByMonth() {
  const list = useDocList('observation')
  if (list.isPending) return <p className="mt-6 text-sm text-muted-foreground">불러오는 중…</p>
  if (list.isError) return <div className="mt-6"><ErrorText>{list.error.message}</ErrorText></div>
  if (list.data.length === 0) return <p className="mt-6 text-sm text-muted-foreground">아직 관찰일지가 없습니다.</p>
  return (
    <ul className="mt-6 divide-y divide-border rounded-lg border border-border" aria-label="달 목록">
      {list.data.map((d) => (
        <li key={d.period}>
          <Link to={`/observation/${d.period}`} className="flex items-baseline gap-3 px-4 py-2.5 transition-colors hover:bg-accent/50">
            <span className="w-28 shrink-0 text-sm font-medium">{d.label || d.period}</span>
            <span className="min-w-0 truncate text-[13px] text-muted-foreground">
              {d.preview || `요소 ${d.element_count}개 · v${d.version}`}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}
