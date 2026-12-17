import { Link } from 'react-router-dom'
import { Placeholder } from '@/components/Placeholder'

export function NotFound() {
  return (
    <Placeholder title="페이지를 찾을 수 없습니다">
      <Link to="/" className="mt-4 inline-block text-sm underline underline-offset-4">
        메인으로 가기
      </Link>
    </Placeholder>
  )
}
