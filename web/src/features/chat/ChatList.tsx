import { useState } from 'react'
import { Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { dateTime } from '@/lib/date'
import { useChatSessions, useDeleteChatSession, type ChatSessionItem } from '@/lib/api'

export function ChatList() {
  const q = useChatSessions()
  const del = useDeleteChatSession()
  const [target, setTarget] = useState<ChatSessionItem | null>(null)
  const sessions = q.data ?? []

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-8">
      <header className="flex items-center justify-between">
        <h1 className="text-xl font-semibold tracking-tight">지난 대화</h1>
        <Link
          to="/"
          className="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-[13px] font-medium transition-colors hover:bg-accent"
        >
          새 대화
        </Link>
      </header>

      {q.isLoading && <p className="mt-6 text-sm text-muted-foreground">불러오는 중…</p>}
      {q.isError && <p className="mt-6 text-sm text-destructive">목록을 불러오지 못했습니다.</p>}
      {q.data && sessions.length === 0 && <p className="mt-6 text-sm text-muted-foreground">지난 대화가 없습니다.</p>}

      <ul className="mt-5 divide-y divide-border rounded-lg border border-border">
        {sessions.map((s) => (
          <li key={s.id} className="group flex items-center gap-2 pr-2 hover:bg-accent/40">
            <Link to={`/chat/${s.id}`} className="min-w-0 flex-1 px-4 py-3">
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate text-sm font-medium">{s.title || '제목 없음'}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{dateTime(s.updated_at)}</span>
              </div>
              {s.last && <p className="mt-0.5 truncate text-[13px] text-muted-foreground">{s.last}</p>}
            </Link>
            <Button size="sm" variant="ghost" aria-label="지우기" onClick={() => setTarget(s)}>
              <Trash2 className="size-3.5" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>

      <Dialog
        open={target !== null}
        onClose={() => {
          setTarget(null)
          del.reset()
        }}
        title="대화를 지울까요?"
        description={`"${target?.title || '제목 없음'}" 대화가 목록에서 사라집니다.`}
      >
        <ErrorText>{del.error?.message}</ErrorText>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setTarget(null)}>
            취소
          </Button>
          <Button
            variant="destructive"
            disabled={del.isPending}
            onClick={() => target && del.mutate(target.id, { onSuccess: () => setTarget(null) })}
          >
            지우기
          </Button>
        </div>
      </Dialog>
    </div>
  )
}
