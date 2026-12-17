import { useEffect, useRef, useState } from 'react'
import { Loader2, Mic, Square } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useToast } from '@/components/ui/toast'
import { ApiError, useTranscribe } from '@/lib/api'
import { dateTime } from '@/lib/date'

type Phase = 'idle' | 'recording' | 'working'

function pickMime() {
  if (typeof MediaRecorder === 'undefined') return undefined
  for (const m of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']) {
    if (MediaRecorder.isTypeSupported(m)) return m
  }
  return undefined
}

function mmss(sec: number) {
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`
}

/** 녹음 → 받아쓰기. 받아쓴 글을 onText로 넘긴다. 녹음 파일은 화면에 남기지 않는다. */
export function VoiceButton({ onText, disabled }: { onText: (text: string) => void; disabled?: boolean }) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [seconds, setSeconds] = useState(0)
  const toast = useToast()
  const onTextRef = useRef(onText)
  const mounted = useRef(true)
  const recorder = useRef<MediaRecorder | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const chunks = useRef<Blob[]>([])
  const transcribe = useTranscribe()

  useEffect(() => { onTextRef.current = onText }, [onText])

  useEffect(() => {
    if (phase !== 'recording') return
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [phase])

  // 화면을 떠나면 마이크를 놓는다
  useEffect(
    () => {
      mounted.current = true
      return () => {
        mounted.current = false
        if (recorder.current && recorder.current.state !== 'inactive') {
          recorder.current.onstop = null
          recorder.current.stop()
        }
        stream.current?.getTracks().forEach((t) => t.stop())
      }
    },
    [],
  )

  async function start() {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      toast('이 화면에서는 녹음을 쓸 수 없습니다.', 'error')
      return
    }
    let s: MediaStream
    try {
      s = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (e) {
      const name = e instanceof DOMException ? e.name : ''
      toast(
        name === 'NotAllowedError' || name === 'SecurityError'
          ? '마이크 사용이 막혀 있습니다. 브라우저(또는 시스템) 설정에서 마이크를 허용해 주세요.'
          : name === 'NotFoundError'
            ? '마이크를 찾을 수 없습니다.'
            : '마이크를 열지 못했습니다.',
        'error',
      )
      return
    }
    if (!mounted.current) {
      s.getTracks().forEach((t) => t.stop())
      return
    }
    stream.current = s
    chunks.current = []
    try {
      const mime = pickMime()
      const rec = new MediaRecorder(s, mime ? { mimeType: mime } : undefined)
      recorder.current = rec
      rec.onerror = () => {
        rec.onstop = null
        if (rec.state !== 'inactive') rec.stop()
        s.getTracks().forEach((t) => t.stop())
        stream.current = null
        chunks.current = []
        setPhase('idle')
        toast('녹음 중 오류가 생겼습니다. 다시 시도해 주세요.', 'error')
      }
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.current.push(e.data)
      }
      rec.onstop = () => {
        s.getTracks().forEach((t) => t.stop())
        stream.current = null
        const blob = new Blob(chunks.current, { type: rec.mimeType || mime || 'audio/webm' })
        chunks.current = []
        if (blob.size === 0) {
          setPhase('idle')
          toast('녹음된 소리가 없습니다.', 'info')
          return
        }
        setPhase('working')
        transcribe.mutate(blob, {
          onSuccess: (r) => {
            if (!mounted.current) return
            setPhase('idle')
            if (r.text.trim()) onTextRef.current(r.text.trim())
            else toast('들린 말이 없습니다.', 'info')
          },
          onError: (e) => {
            if (!mounted.current) return
            setPhase('idle')
            if (e instanceof ApiError && e.status === 429) {
              const at = typeof e.body.reset_at === 'string' ? e.body.reset_at : null
              toast(`사용 한도를 넘었습니다. ${at ? `${dateTime(at, true)}에 다시 쓸 수 있어요.` : '언제 풀리는지 알 수 없습니다.'}`, 'error')
            } else toast(e.message, 'error')
          },
        })
      }
      setSeconds(0)
      rec.start()
      setPhase('recording')
    } catch {
      s.getTracks().forEach((t) => t.stop())
      stream.current = null
      recorder.current = null
      setPhase('idle')
      toast('녹음을 시작하지 못했습니다. 다시 시도해 주세요.', 'error')
    }
  }

  function stop() {
    if (recorder.current && recorder.current.state !== 'inactive') recorder.current.stop()
  }

  return (
    <div className="flex flex-col items-end gap-1">
      {phase === 'recording' ? (
        <Button size="sm" variant="destructive" onClick={stop}>
          <Square className="size-3.5 fill-current" aria-hidden />
          멈추기 <span className="tabular-nums">{mmss(seconds)}</span>
        </Button>
      ) : phase === 'working' ? (
        <Button size="sm" variant="outline" disabled>
          <Loader2 className="size-3.5 animate-spin" aria-hidden />
          받아쓰는 중
        </Button>
      ) : (
        <Button size="sm" variant="outline" onClick={start} disabled={disabled}>
          <Mic className="size-3.5" aria-hidden />
          말로 입력
        </Button>
      )}
    </div>
  )
}
