import { useParams } from 'react-router-dom'
import { Placeholder } from '@/components/Placeholder'

/** 경로 매개변수를 보여 주는 빈 화면 */
export function ParamPlaceholder({ title, name }: { title: string; name: string }) {
  const params = useParams()
  return <Placeholder title={title} params={`${name} = ${params[name] ?? ''}`} />
}
