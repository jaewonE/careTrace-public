import { Link } from 'react-router-dom'
import { ChildName } from '@/components/ChildName'
import { useChildren, useChildrenIndex } from '@/lib/api'
import { ErrorText } from '@/components/ui/dialog'

/** 아이별 묶기: 아이 머리 + 문서 목록(최근순, 누르면 해당 요소로) */
export function ChildGroups({ type, empty }: { type: 'notice' | 'observation'; empty: string }) {
  const idx = useChildrenIndex(type)
  const children = useChildren('all')
  const byId = new Map((children.data ?? []).map((c) => [c.id, c]))
  if (idx.isPending) return <p className="mt-6 text-sm text-muted-foreground">불러오는 중…</p>
  if (idx.isError) return <div className="mt-6"><ErrorText>{idx.error.message}</ErrorText></div>
  const groups = idx.data.filter((g) => g.items.length > 0)
  if (groups.length === 0) return <p className="mt-6 text-sm text-muted-foreground">{empty}</p>
  return (
    <div className="mt-5 grid gap-5">
      {groups.map((g) => {
        const child = byId.get(g.child_id)
        return (
          <section key={g.child_id} aria-label={child?.name ?? `아이 ${g.child_id}`}>
            <h2 className="text-sm font-semibold">
              {child ? <ChildName child={child} size={22} /> : `아이 ${g.child_id}`}
              <span className="ml-2 text-xs font-normal text-muted-foreground">{g.items.length}건</span>
            </h2>
            <ul className="mt-1.5 flex flex-wrap gap-x-1 gap-y-1">
              {g.items.map((it) => (
                <li key={`${it.period}-${it.key}`}>
                  <Link
                    to={it.path}
                    className="block rounded-md border border-border px-2.5 py-1 text-[13px] transition-colors hover:bg-accent"
                  >
                    {it.label}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}
