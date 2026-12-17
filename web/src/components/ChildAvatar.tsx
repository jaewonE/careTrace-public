import { useState } from 'react'
import { photoUrl } from '@/lib/api'
import { cn } from '@/lib/utils'

export interface AvatarChild {
  id: number
  name: string
  has_photo: boolean
  photo_version: number
}

/** 사진이 있으면 원형 사진, 없으면 이름 첫 글자 원. 아이 이름 옆에는 항상 이것을 쓴다. */
export function ChildAvatar({
  child,
  size = 28,
  className,
}: {
  child: AvatarChild
  size?: number
  className?: string
}) {
  const [failed, setFailed] = useState<string | null>(null)
  const src = child.has_photo ? photoUrl(child) : null
  const style = { width: size, height: size, fontSize: Math.max(10, Math.round(size * 0.42)) }
  if (src && failed !== src) {
    return (
      <img
        src={src}
        alt=""
        style={style}
        onError={() => setFailed(src)}
        className={cn('shrink-0 rounded-full bg-muted object-cover', className)}
      />
    )
  }
  return (
    <span
      aria-hidden
      style={style}
      className={cn(
        'inline-flex shrink-0 items-center justify-center rounded-full bg-muted font-medium text-muted-foreground',
        className,
      )}
    >
      {child.name.trim().charAt(0)}
    </span>
  )
}
