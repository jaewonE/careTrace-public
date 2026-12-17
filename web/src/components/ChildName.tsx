import { ChildAvatar, type AvatarChild } from '@/components/ChildAvatar'
import { cn } from '@/lib/utils'

/** 아바타 + 이름 */
export function ChildName({
  child,
  text,
  size = 24,
  className,
}: {
  child: AvatarChild
  /** 이름 대신 보일 글(짧은 이름 등) */
  text?: string
  size?: number
  className?: string
}) {
  return (
    <span className={cn('inline-flex items-center gap-2', className)}>
      <ChildAvatar child={child} size={size} />
      <span>{text ?? child.name}</span>
    </span>
  )
}
