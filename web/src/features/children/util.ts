import type { ChildStatus } from '@/lib/api'

export function todayStr() {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** 'YYYY-MM-DD' → 'M월 D일' (연도가 다르면 앞에 연도) */
export function koDate(s: string, withYear = false) {
  const [y, m, d] = s.split('-').map(Number)
  return `${withYear ? `${y}년 ` : ''}${m}월 ${d}일`
}

/** 하루 전 날짜 */
export function dayBefore(s: string) {
  const [y, m, d] = s.split('-').map(Number)
  const t = new Date(Date.UTC(y, m - 1, d - 1))
  return t.toISOString().slice(0, 10)
}

export function period(start: string, end: string | null) {
  return `${koDate(start, true)} ~ ${end ? koDate(end, true) : '현재'}`
}

export const statusLabel: Record<ChildStatus, string> = {
  active: '활성',
  inactive: '비활성',
  past: '지난 반',
}
