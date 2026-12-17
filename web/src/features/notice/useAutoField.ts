import { useCallback, useEffect, useRef, useState } from 'react'
import { useElementSave } from '@/components/useElementSave'
import { ApiError, type DocElement, type DocType } from '@/lib/api'

export type FieldStatus = 'idle' | 'saving' | 'saved' | 'error' | 'conflict'

const DELAY = 800
const sameText = (text: string) => text

/**
 * 입력 요소(메모 등) 자동 저장. 입력이 멈추고 0.8초 뒤 저장한다.
 * base_hash는 마지막으로 받은 hash. 문서가 아직 없으면 첫 저장이 문서를 만든다.
 */
export function useAutoField(date: string, key: string, server: DocElement | undefined, type: DocType = 'notice', readText = sameText) {
  const save = useElementSave(type, date)
  // 저장 글 중 교사가 고칠 부분만 읽을 때도 원본 hash는 그대로 써서 충돌을 검사한다.
  const serverText = readText(server?.text ?? '')
  const [value, setValueState] = useState(serverText)
  const [status, setStatus] = useState<FieldStatus>('idle')
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState<{ text: string; hash: string } | null>(null)
  const valueRef = useRef(value)
  const hashRef = useRef<string | null>(server?.hash || null)
  const savedText = useRef(serverText)
  const dirty = useRef(false)
  const conflictRef = useRef(false)
  const failedRef = useRef(false)
  const busy = useRef<Promise<void> | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const area = useRef<HTMLTextAreaElement | null>(null)
  const mutate = save.mutateAsync

  // 서버 글이 바뀌면(다시 불러온 것, 되돌리기 등) 고치는 중이 아닐 때만 따라간다
  useEffect(() => {
    if (!server) return
    hashRef.current = server.hash || null
    if (!dirty.current && serverText !== valueRef.current) {
      valueRef.current = serverText
      savedText.current = serverText
      setValueState(serverText)
    }
  }, [server?.hash, serverText]) // eslint-disable-line react-hooks/exhaustive-deps

  const run = useCallback(async (): Promise<void> => {
    if (busy.current) {
      await busy.current
      if (!dirty.current) return
    }
    if (!dirty.current || conflictRef.current) return
    const p = (async () => {
      const text = valueRef.current
      setStatus('saving')
      failedRef.current = false
      try {
        const r = await mutate({ key, text, baseHash: hashRef.current })
        hashRef.current = r.hash
        savedText.current = text
        if (valueRef.current === text) dirty.current = false
        setStatus('saved')
      } catch (e) {
        if (e instanceof ApiError && e.status === 409 && typeof e.body.current_hash === 'string') {
          conflictRef.current = true
          setConflict({ text: readText(String(e.body.current_text ?? '')), hash: e.body.current_hash })
          setStatus('conflict')
        } else {
          failedRef.current = true
          setError(e instanceof Error ? e.message : '저장하지 못했습니다')
          setStatus('error')
        }
      }
    })()
    busy.current = p
    await p
    busy.current = null
    if (dirty.current && !conflictRef.current && !failedRef.current) await run()
  }, [key, mutate, readText]) // eslint-disable-line react-hooks/exhaustive-deps
  const flush = useCallback(async () => {
    clearTimeout(timer.current)
    await run()
  }, [run])

  const setValue = useCallback(
    (v: string) => {
      valueRef.current = v
      setValueState(v)
      dirty.current = v !== savedText.current
      failedRef.current = false
      setStatus('idle')
      clearTimeout(timer.current)
      if (dirty.current) timer.current = setTimeout(() => void run(), DELAY)
    },
    [run],
  )

  /** 글 맨 뒤에 붙이고 커서를 끝으로 옮긴 뒤 바로 저장한다 */
  const insert = useCallback(
    (text: string) => {
      const el = area.current
      const cur = valueRef.current
      const sep = cur && !/\s$/.test(cur) ? ' ' : ''
      const next = cur + sep + text
      setValue(next)
      requestAnimationFrame(() => {
        if (el) {
          el.focus()
          el.setSelectionRange(el.value.length, el.value.length)
        }
      })
      void flush()
    },
    [setValue, flush],
  )

  function resolveOverwrite() {
    if (!conflict) return
    hashRef.current = conflict.hash
    conflictRef.current = false
    setConflict(null)
    void flush()
  }
  function resolveTakeCurrent() {
    if (!conflict) return
    hashRef.current = conflict.hash
    valueRef.current = conflict.text
    savedText.current = conflict.text
    dirty.current = false
    conflictRef.current = false
    setValueState(conflict.text)
    setConflict(null)
    setStatus('idle')
  }

  // 화면을 떠날 때 남은 것을 저장한다
  useEffect(
    () => () => {
      clearTimeout(timer.current)
      if (dirty.current && !conflictRef.current) void run()
    },
    [run],
  )

  return { value, setValue, status, error, conflict, resolveOverwrite, resolveTakeCurrent, flush, insert, area }
}
