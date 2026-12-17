import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ChatInput } from '@/features/chat/ChatInput'
import {
  AttachedNames,
  FILES_ONLY_TEXT,
  ErrorBox,
  LinkButtons,
  RichText,
  ToolLines,
  liveTools,
  savedTools,
  splitAttachments,
} from '@/features/chat/ChatParts'
import { ErrorText } from '@/components/ui/dialog'
import {
  api,
  useChatSession,
  useChatStream,
  usePostChatMessage,
  useRefreshChat,
  type ChatSessionData,
} from '@/lib/api'

export function ChatSession() {
  const raw = useParams().id
  const id = raw && /^\d+$/.test(raw) ? Number(raw) : null
  if (id === null) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">대화 주소가 올바르지 않습니다.</p>
        <Link to="/" className="mt-2 inline-block text-sm underline">
          새 대화로
        </Link>
      </div>
    )
  }
  return <Session key={id} id={id} />
}

function Session({ id }: { id: number }) {
  const location = useLocation()
  const navigate = useNavigate()
  const q = useChatSession(id)
  const refresh = useRefreshChat()
  const post = usePostChatMessage()
  const [text, setText] = useState('')
  const [sendError, setSendError] = useState('')
  const [pending, setPending] = useState<{ text: string; files: string[] } | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  const { stream, open, clear } = useChatStream(
    id,
    () => refresh(id),
    async () => (await api.get<ChatSessionData>(`/api/chat/sessions/${id}`)).running,
  )

  // 방금 보내고 넘어왔거나 이미 도는 중이면 스트림을 연다
  const fresh = !!(location.state as { fresh?: boolean } | null)?.fresh
  const startedFresh = useRef(false)
  useEffect(() => {
    if (fresh && !startedFresh.current) {
      startedFresh.current = true
      open()
      // 뒤로 가기·새로고침에서 다시 열지 않게 state를 비운다
      navigate(location.pathname, { replace: true, state: null })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fresh])
  const running = q.data?.running ?? false
  useEffect(() => {
    if (running && !stream.live && !stream.error && !startedFresh.current) open()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running])

  const messages = q.data?.messages ?? []
  // 보낸 글이 저장돼 목록에 들어오면 임시 표시를 비운다
  const last = messages.length ? messages[messages.length - 1] : null
  useEffect(() => {
    if (pending && last?.role === 'user' && splitAttachments(last.content).text === pending.text) setPending(null)
  }, [pending, last])

  const busy = stream.live || running
  const showLive = stream.live || (running && !stream.error)

  // 아래로 따라가기
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, stream.text, stream.tools.length, stream.links.length, pending, stream.error])

  async function send(override: string | undefined, files: string[]) {
    const v = (override ?? text).trim()
    if ((!v && !files.length) || busy) return false
    setSendError('')
    setPending({ text: v || FILES_ONLY_TEXT, files: files.map((p) => (p.split(/[\\/]/).pop() ?? p).replace(/^[0-9a-f]{8}_/, '')) })
    setText('')
    try {
      await post.mutateAsync({ id, text: v, files })
      clear()
      open()
      refresh(id)
      return true
    } catch (e) {
      setPending(null)
      setText(v)
      setSendError(e instanceof Error ? e.message : '보내지 못했습니다.')
      return false
    }
  }

  if (q.isError) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">이 대화를 찾을 수 없습니다.</p>
        <Link to="/chats" className="mt-2 inline-block text-sm underline">
          지난 대화로
        </Link>
      </div>
    )
  }

  const pendingShown = !!pending && !(last?.role === 'user' && splitAttachments(last.content).text === pending.text)

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-2xl flex-col gap-5 px-10 py-8">
          {q.data && <h1 className="sr-only">{q.data.session.title || '제목 없음'}</h1>}
          {messages.map((m) =>
            m.role === 'user' ? (
              <UserBubble key={m.id} {...splitAttachments(m.content)} />
            ) : (
              <div key={m.id}>
                <ToolLines tools={savedTools(m.tools)} />
                {m.content && <RichText text={m.content} />}
                {m.status === 'error' && !stream.error && (
                  <ErrorBox error={{ error: '답을 끝까지 만들지 못했습니다.' }} />
                )}
                <LinkButtons links={m.links} />
              </div>
            ),
          )}
          {pendingShown && pending && <UserBubble {...pending} />}
          {showLive && (
            <div>
              <ToolLines tools={liveTools(stream.tools)} />
              {stream.text ? (
                <RichText text={stream.text} />
              ) : (
                stream.tools.length === 0 && <p className="text-sm text-muted-foreground">답을 만드는 중…</p>
              )}
              <LinkButtons links={stream.links} />
            </div>
          )}
          {stream.error && <ErrorBox error={stream.error} />}
          <div ref={bottom} />
        </div>
      </div>
      <div className="bg-background">
        <div className="mx-auto max-w-2xl px-10 py-4">
          <ChatInput
            value={text}
            onChange={setText}
            onSend={(t, f) => send(t, f)}
            disabled={busy}
            placeholder={busy ? '답을 만드는 중입니다.' : '메시지를 적어 주세요.'}
          />
          <ErrorText>{sendError}</ErrorText>
        </div>
      </div>
    </div>
  )
}

function UserBubble({ text, files = [] }: { text: string; files?: string[] }) {
  return (
    <div className="flex flex-col items-end">
      <AttachedNames files={files} />
      <div className="max-w-[85%] rounded-2xl bg-secondary px-4 py-2 text-sm leading-relaxed whitespace-pre-wrap">
        {text}
      </div>
    </div>
  )
}
