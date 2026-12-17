import { useMutation } from '@tanstack/react-query'
import { api, ApiError, useRefreshDoc, type DocType, type SavedElement } from '@/lib/api'

export interface SaveArgs {
  key: string
  text: string
  baseHash: string | null
}

/**
 * 요소 저장. 성공하면 문서·버전·목록 쿼리를 다시 불러온다.
 * 409(다른 곳에서 먼저 고침)이면 문서도 다시 불러오고, ApiError의 body에 current_text·current_hash가 있다.
 */
export function useElementSave(type: DocType, period: string) {
  const refresh = useRefreshDoc()
  return useMutation<SavedElement, ApiError, SaveArgs>({
    mutationFn: ({ key, text, baseHash }) =>
      api.put<SavedElement>(
        `/api/docs/${type}/${encodeURIComponent(period)}/elements/${encodeURIComponent(key)}`,
        { text, base_hash: baseHash },
      ),
    onSettled: () => refresh(type, period),
  })
}
