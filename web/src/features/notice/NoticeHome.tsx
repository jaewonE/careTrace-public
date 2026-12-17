import { Navigate } from 'react-router-dom'
import { todayStr } from '@/features/children/util'

/** /notice → 오늘 날짜 화면 */
export function NoticeHome() {
  return <Navigate to={`/notice/${todayStr()}`} replace />
}
