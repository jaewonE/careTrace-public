import { Link } from 'react-router-dom'
import { shortDate } from '@/lib/date'
import { useUnresolved } from '@/lib/api'

/** 아이 목록 위: 전체 미확인 장면 수와 날짜별 바로 가기(누르면 그날 알림장의 이름 확인 상자). 0이면 아무것도 안 보인다. */
export function UnresolvedSummary() {
  const q = useUnresolved()
  const data = q.data
  if (!data || data.count === 0) return null
  return (
    <section aria-label="이름 확인" className="mt-6 rounded-lg border border-border bg-muted/30 p-4">
      <h2 className="text-sm font-semibold">이름 확인이 필요한 장면 {data.count}개</h2>
      <p className="mt-0.5 text-xs text-muted-foreground">날짜를 누르면 그날 알림장의 이름 확인으로 갑니다.</p>
      <ul className="mt-2 flex flex-wrap gap-2">
        {data.dates.map((d) => (
          <li key={d.date}>
            <Link to={d.path} className="inline-block rounded-md border border-border bg-background px-2.5 py-1 text-sm hover:bg-accent">
              {shortDate(d.date)} · {d.count}개
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
