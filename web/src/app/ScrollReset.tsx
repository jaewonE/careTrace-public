import { useLayoutEffect } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * 경로가 바뀌면 본문(Layout의 main) 스크롤을 맨 위로 올린다.
 * 채팅(/chat/:id)은 자체 스크롤 영역이 마지막 메시지로 내려가므로 건드리지 않는다.
 * 주소에 #해시가 있으면 useAnchorScroll이 맡는다.
 */
export function ScrollReset() {
  const { pathname, hash } = useLocation()
  useLayoutEffect(() => {
    if (hash || pathname.startsWith('/chat/')) return
    document.querySelector('main')?.scrollTo({ top: 0 })
    window.scrollTo({ top: 0 })
  }, [pathname, hash])
  return null
}
