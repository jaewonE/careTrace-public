import { useMutation } from '@tanstack/react-query'
import { api, type LlmCli } from '@/lib/api'

export interface CliTestResult {
  ok: boolean
  cli: LlmCli
  model: string
  seconds: number
  reply?: string
  error?: string
  quota?: { reset_at: string | null }
}

/** CLI에 한 줄을 보내 본다. 실제 모델 사용량을 쓴다. 실패는 ok=false로 오고 예외가 아니다. */
export function useCliTest() {
  return useMutation({
    mutationFn: (v: { cli: LlmCli; model?: string }) => api.post<CliTestResult>('/api/admin/cli-test', v),
  })
}

export type FolderKind = 'data' | 'logs' | 'exports' | 'hangul'

export function useOpenFolder() {
  return useMutation({
    mutationFn: (which: FolderKind) => api.post<{ opened: string }>('/api/admin/open-folder', { which }),
  })
}
