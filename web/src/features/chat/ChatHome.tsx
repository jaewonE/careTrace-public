import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChatInput } from '@/features/chat/ChatInput'
import { ErrorText } from '@/components/ui/dialog'
import { useCreateChatSession, usePostChatMessage } from '@/lib/api'

const EXAMPLES = ['오늘 할 일 알려 줘', '이번 주 보육일지 상황', '아이 목록 보여 줘']

export function ChatHome() {
  const navigate = useNavigate()
  const create = useCreateChatSession()
  const post = usePostChatMessage()
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(t: string, files: string[] = []) {
    const v = t.trim()
    if ((!v && !files.length) || busy) return false
    setBusy(true)
    setError('')
    try {
      const s = await create.mutateAsync()
      await post.mutateAsync({ id: s.id, text: v, files })
      navigate(`/chat/${s.id}`, { state: { fresh: true } })
      return true
    } catch (e) {
      setError(e instanceof Error ? e.message : '보내지 못했습니다.')
      setBusy(false)
      return false
    }
  }

  return (
    <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center px-10 py-10">
      <h1 className="mb-6 text-center text-2xl font-semibold tracking-tight">무엇을 도와드릴까요?</h1>
      <ChatInput
        value={text}
        onChange={setText}
        onSend={(t, f) => send(t ?? text, f)}
        busy={busy}
        minRows={4}
        autoFocus
        placeholder="공개용 대화 예시입니다. 가상의 질문을 입력해 보세요."
      />
      <div className="mt-3">
        <ErrorText>{error}</ErrorText>
      </div>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        {EXAMPLES.map((ex) => (
          <button
            key={ex}
            type="button"
            disabled={busy}
            onClick={() => send(ex)}
            className="rounded-full border border-input bg-background px-3.5 py-1.5 text-[13px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-50"
          >
            {ex}
          </button>
        ))}
      </div>
    </div>
  )
}
