import { useCallback, useEffect, useState } from 'react'

export const SIDEBAR_DEFAULT = 240
export const SIDEBAR_MIN = 200
const SIDEBAR_MAX = 400
const KEY = 'caretrace.sidebarWidth'

function maxWidth() {
  return Math.max(SIDEBAR_MIN, Math.min(SIDEBAR_MAX, window.innerWidth - 560))
}
function clamp(w: number) {
  return Math.round(Math.min(maxWidth(), Math.max(SIDEBAR_MIN, w)))
}
function load(): number {
  try {
    const raw = localStorage.getItem(KEY)
    const n = Number(raw)
    if (raw !== null && Number.isFinite(n)) return Math.round(Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, n)))
  } catch { /* 저장소 사용 불가 */ }
  return SIDEBAR_DEFAULT
}

/** 사이드바 너비(px). 드래그·키보드로 조절하고 localStorage에 저장한다. */
export function useSidebarWidth() {
  // 저장한 너비(사용자가 고른 값)는 그대로 두고, 화면에는 창 크기에 맞춰 줄인 값을 쓴다.
  // 창이 좁아졌다 다시 넓어지면 고른 너비로 돌아간다.
  const [chosen, setChosen] = useState(load)
  const [max, setMax] = useState(maxWidth)
  const width = Math.min(max, chosen)

  const setWidth = useCallback((w: number) => {
    const v = clamp(w)
    setChosen(v)
    try { localStorage.setItem(KEY, String(v)) } catch { /* 무시 */ }
  }, [])

  useEffect(() => {
    const onResize = () => setMax(maxWidth())
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  return { width, max, min: SIDEBAR_MIN, setWidth, reset: () => setWidth(SIDEBAR_DEFAULT) }
}
