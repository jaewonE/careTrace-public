import { Navigate } from 'react-router-dom'
import { todayStr } from '@/features/children/util'
import { isoWeekOf } from '@/lib/date'

/** /journal → 이번 주 화면 */
export function JournalHome() {
  return <Navigate to={`/journal/${isoWeekOf(todayStr())}`} replace />
}
