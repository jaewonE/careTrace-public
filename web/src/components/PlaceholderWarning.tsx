import { useState } from 'react'
import { TriangleAlert, X } from 'lucide-react'

/**
 * 아이를 가리키는 'OO'·'00' 자리. 숫자·영문자 속(2000, GOOD), 시각·소수 속(10:00), 단위 앞(00시)은 아니다.
 * 백엔드 `services/placeholder_names.PLACEHOLDER`와 같은 경계 규칙이다. `○○`(동그라미)는 해당 없음.
 */
const PLACEHOLDER = /(?<![0-9A-Za-z])(?<![0-9][:.,])(?:OO|00)(?![0-9A-Za-z])(?![:.,][0-9])(?![시분초원개명년월일번세살층호쪽])/

export const hasPlaceholderName = (text: string) => PLACEHOLDER.test(text)

/**
 * 날짜별 일지 카드 아래 경고. 글에 'OO'·'00' 같은 자리 표시가 있을 때만 나타난다.
 * X로 끈 상태는 저장하지 않는다(페이지를 다시 열면 다시 보인다).
 */
export function PlaceholderWarning({ text }: { text: string }) {
  const [closed, setClosed] = useState(false)
  if (closed || !hasPlaceholderName(text)) return null
  return (
    <div
      role="alert"
      className="mt-3 flex items-start gap-2 rounded-md border border-kind-observation/50 bg-flash px-3 py-2 text-[13px] leading-[19.5px]"
    >
      <TriangleAlert className="mt-[3px] size-3.5 shrink-0 text-kind-observation" aria-hidden />
      <p className="min-w-0 flex-1">날짜별 일지에 'OO'처럼 아이를 가리키는 표시가 있습니다. 확인 후 직접 고쳐 주세요.</p>
      <button
        type="button"
        aria-label="경고 닫기"
        onClick={() => setClosed(true)}
        className="-mr-1 inline-flex size-5 shrink-0 items-center justify-center rounded-sm text-muted-foreground hover:bg-black/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        <X className="size-3.5" aria-hidden />
      </button>
    </div>
  )
}
