import { useMemo } from 'react'
import { useDocList } from '@/lib/api'
import { isDateStr, isoWeekOf, isWeekStr, weekLabel } from '@/lib/date'

export interface WeekItem {
  week: string
  label: string
  /** 주간 요소가 있는가 */
  hasJournal: boolean
  preview: string
  version: number | null
  /** 그 주의 알림장 문서 수 */
  noticeDays: number
}

/**
 * 주 목록(최근 주 위). 주간 일지 문서가 있는 주에, 알림장 날짜로 모은 주를 더한다.
 * 문서가 없는 주는 "주간 일지 없음"으로 나온다.
 */
export function useWeekItems() {
  const journal = useDocList('journal')
  const notice = useDocList('notice')
  const items = useMemo(() => {
    const map = new Map<string, WeekItem>()
    for (const d of journal.data ?? []) {
      if (!isWeekStr(d.period)) continue
      map.set(d.period, {
        week: d.period,
        label: d.label || weekLabel(d.period),
        hasJournal: (d.part_count ?? 0) > 0,
        preview: d.preview ?? '',
        version: d.version,
        noticeDays: 0,
      })
    }
    const counts = new Map<string, number>()
    for (const d of notice.data ?? []) {
      if (!isDateStr(d.period)) continue
      const w = isoWeekOf(d.period)
      counts.set(w, (counts.get(w) ?? 0) + 1)
    }
    for (const [w, n] of counts) {
      const cur = map.get(w)
      if (cur) cur.noticeDays = n
      else
        map.set(w, {
          week: w,
          label: weekLabel(w),
          hasJournal: false,
          preview: '',
          version: null,
          noticeDays: n,
        })
    }
    return [...map.values()].sort((a, b) => (a.week < b.week ? 1 : -1))
  }, [journal.data, notice.data])
  return { items, isPending: journal.isPending && notice.isPending, error: journal.error ?? notice.error }
}
