import type { ChildStatus } from '@/lib/api'
import { cn } from '@/lib/utils'
import { statusLabel } from './util'

export function StatusBadge({ status }: { status: ChildStatus }) {
  return (
    <span
      className={cn(
        'rounded-full px-2 py-0.5 text-xs',
        status === 'active' && 'bg-success/10 text-success',
        status === 'inactive' && 'bg-muted text-muted-foreground',
        status === 'past' && 'border border-border text-muted-foreground',
      )}
    >
      {statusLabel[status]}
    </span>
  )
}
