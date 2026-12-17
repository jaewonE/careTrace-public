import { useEffect, useRef } from 'react'

function decode(hash: string) {
  try {
    return decodeURIComponent(hash.slice(1))
  } catch {
    return hash.slice(1)
  }
}

/** id가 같은 요소로 스크롤하고 잠깐 강조한다. 요소가 없으면 false */
export function jumpTo(id: string): (() => void) | false {
  const el = document.getElementById(id)
  if (!el) return false
  el.scrollIntoView({ block: 'start', behavior: 'smooth' })
  el.classList.add('anchor-flash')
  const t = setTimeout(() => el.classList.remove('anchor-flash'), 2400)
  return () => clearTimeout(t)
}

/** 주소의 해시(#키, 인코딩 포함)가 가리키는 카드로 스크롤·강조한다. ready가 true가 된 뒤에 찾는다. */
export function useAnchorScroll(hash: string, ready: boolean) {
  const flashed = useRef('')
  useEffect(() => {
    if (!hash || !ready) return
    const id = decode(hash)
    if (flashed.current === id) return
    const done = jumpTo(id)
    if (!done) return
    flashed.current = id
    return done
  }, [hash, ready])
}
