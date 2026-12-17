const WEEK = ['일', '월', '화', '수', '목', '금', '토']

function parts(s: string) {
  const [y, m, d] = s.split('-').map(Number)
  return { y, m, d }
}

/** 'YYYY-MM-DD'에 일 수를 더한다 */
export function addDays(s: string, n: number) {
  const { y, m, d } = parts(s)
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10)
}

export function weekdayShort(s: string) {
  const { y, m, d } = parts(s)
  return WEEK[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]
}

/** 2026년 10월 26일 (월요일) */
export function longDate(s: string) {
  const { y, m, d } = parts(s)
  return `${y}년 ${m}월 ${d}일 (${weekdayShort(s)}요일)`
}

/** 10월 26일 (월) */
export function shortDate(s: string) {
  const { m, d } = parts(s)
  return `${m}월 ${d}일 (${weekdayShort(s)})`
}

export function isDateStr(s: string | undefined): s is string {
  return !!s && /^\d{4}-\d{2}-\d{2}$/.test(s)
}

/** ISO 시각 → "11월 14일 오전 11:08" (지역 시각). 시간대 표시가 없으면 로컬 시각으로 읽는다. */
export function dateTime(iso: string, assumeUtc = false) {
  const hasTz = /(Z|[+-]\d{2}:?\d{2})$/.test(iso)
  const dt = new Date(!hasTz && assumeUtc ? `${iso}Z` : iso)
  if (Number.isNaN(dt.getTime())) return iso
  const h = dt.getHours()
  const h12 = h % 12 === 0 ? 12 : h % 12
  return `${dt.getMonth() + 1}월 ${dt.getDate()}일 ${h < 12 ? '오전' : '오후'} ${h12}:${String(dt.getMinutes()).padStart(2, '0')}`
}

// ---------- ISO 주 (2026-W44, 월~일) ----------

export function isWeekStr(s: string | undefined): s is string {
  return !!s && /^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/.test(s)
}

/** 날짜가 속한 ISO 주 */
export function isoWeekOf(s: string) {
  const { y, m, d } = parts(s)
  const t = new Date(Date.UTC(y, m - 1, d))
  const day = t.getUTCDay() || 7
  t.setUTCDate(t.getUTCDate() + 4 - day) // 그 주의 목요일
  const year = t.getUTCFullYear()
  const jan1 = Date.UTC(year, 0, 1)
  const n = Math.ceil(((t.getTime() - jan1) / 86400000 + 1) / 7)
  return `${year}-W${String(n).padStart(2, '0')}`
}

/** 주의 월요일 */
export function weekMonday(week: string) {
  const [y, w] = week.split('-W').map(Number)
  const jan4 = new Date(Date.UTC(y, 0, 4))
  const day = jan4.getUTCDay() || 7
  return new Date(Date.UTC(y, 0, 4 - day + 1 + (w - 1) * 7)).toISOString().slice(0, 10)
}

export function addWeeks(week: string, n: number) {
  return isoWeekOf(addDays(weekMonday(week), n * 7))
}

/** 월~일 일곱 날짜 */
export function weekDates(week: string) {
  const mon = weekMonday(week)
  return Array.from({ length: 7 }, (_, i) => addDays(mon, i))
}

/** 10/26~11/1 */
export function weekRange(week: string) {
  const mon = weekMonday(week)
  const sun = addDays(mon, 6)
  const a = parts(mon)
  const b = parts(sun)
  return `${a.m}/${a.d}~${b.m}/${b.d}`
}

/** 주간 일지가 아직 없는 주의 이름: 서버(core)와 같은 식, 월~금. '10월 4주 (10/26~10/30)' */
export function weekLabel(week: string) {
  const mon = weekMonday(week)
  const a = parts(mon)
  const b = parts(addDays(mon, 4))
  return `${a.m}월 ${Math.floor((a.d - 1) / 7) + 1}주 (${a.m}/${a.d}~${b.m}/${b.d})`
}

/** 10/26 (월) */
export function dayLabel(s: string) {
  const { m, d } = parts(s)
  return `${m}/${d} (${weekdayShort(s)})`
}

/** 'YYYY-MM' 에 달 수를 더한다 */
export function addMonths(ym: string, n: number) {
  const [y, m] = ym.split('-').map(Number)
  const t = new Date(Date.UTC(y, m - 1 + n, 1))
  return t.toISOString().slice(0, 7)
}

/** 그 달 달력 칸(월요일 시작). 앞뒤는 null로 채운다 */
export function monthGrid(ym: string): (string | null)[] {
  const [y, m] = ym.split('-').map(Number)
  const first = new Date(Date.UTC(y, m - 1, 1))
  const lead = ((first.getUTCDay() || 7) - 1)
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate()
  const cells: (string | null)[] = Array(lead).fill(null)
  for (let d = 1; d <= days; d++) cells.push(`${ym}-${String(d).padStart(2, '0')}`)
  while (cells.length % 7) cells.push(null)
  return cells
}
