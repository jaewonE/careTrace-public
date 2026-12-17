import { Navigate } from 'react-router-dom'
import { todayStr } from '@/features/children/util'

/** /observation → 이번 달 화면(달 화면은 5단계) */
export function ObservationHome() {
  return <Navigate to={`/observation/${todayStr().slice(0, 7)}`} replace />
}
