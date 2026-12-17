import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ChevronRight, UserPlus } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { ChildName } from '@/components/ChildName'
import { Button } from '@/components/ui/button'
import { ErrorText } from '@/components/ui/dialog'
import { Switch } from '@/components/ui/switch'
import { api, useChildren, useCurrentTerm, useRefreshPeople, type Child } from '@/lib/api'
import { NewChildDialog } from './NewChildDialog'
import { StatusBadge } from './StatusBadge'
import { UnresolvedSummary } from './UnresolvedSummary'
import { period } from './util'

export function ChildrenList() {
  const term = useCurrentTerm()
  const current = useChildren('current')
  const all = useChildren('all')
  const refresh = useRefreshPeople()
  const [open, setOpen] = useState(false)
  const [showPast, setShowPast] = useState(false)
  const navigate = useNavigate()

  const toggle = useMutation({
    mutationFn: ({ id, active }: { id: number; active: boolean }) =>
      api.post(`/api/children/${id}/active`, { active }),
    onSuccess: refresh,
  })

  const past = (all.data ?? []).filter((c) => c.status === 'past')
  const t = term.data

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <div className="flex items-start justify-between gap-4">
        <h1 className="text-xl font-semibold tracking-tight">아이 목록</h1>
        <Button size="sm" onClick={() => setOpen(true)} disabled={!t}>
          <UserPlus className="size-4" aria-hidden />
          아이 등록
        </Button>
      </div>

      {term.isSuccess &&
        (t ? (
          <p className="mt-2 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{t.name}</span> · {t.age_group} ·{' '}
            {period(t.start_date, t.end_date)}
          </p>
        ) : (
          <div className="mt-6 rounded-lg border border-dashed border-border p-6 text-center">
            <p className="text-sm font-medium">반을 먼저 만드세요</p>
            <p className="mt-1 text-sm text-muted-foreground">아이는 현재 반에 등록됩니다.</p>
            <Button className="mt-4" size="sm" onClick={() => navigate('/children/terms')}>
              반 만들기로 가기
            </Button>
          </div>
        ))}

      <UnresolvedSummary />

      <ErrorText>{toggle.error?.message}</ErrorText>

      {t && (
        <ul className="mt-6 divide-y divide-border rounded-lg border border-border">
          {current.data?.length === 0 && (
            <li className="px-4 py-6 text-center text-sm text-muted-foreground">
              등록한 아이가 없습니다. 위의 "아이 등록"으로 시작하세요.
            </li>
          )}
          {current.data?.map((c) => (
            <Row key={c.id} child={c}>
              <Switch
                label={`${c.name} 활성`}
                checked={c.status === 'active'}
                disabled={toggle.isPending}
                onChange={(active) => toggle.mutate({ id: c.id, active })}
              />
            </Row>
          ))}
        </ul>
      )}

      {t && past.length > 0 && (
        <section className="mt-8">
          <button
            type="button"
            onClick={() => setShowPast((v) => !v)}
            aria-expanded={showPast}
            className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
          >
            <ChevronRight className={`size-4 transition-transform ${showPast ? 'rotate-90' : ''}`} aria-hidden />
            지난 반 아이 보기 ({past.length})
          </button>
          {showPast && (
            <ul className="mt-3 divide-y divide-border rounded-lg border border-border">
              {past.map((c) => (
                <Row key={c.id} child={c}>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={toggle.isPending}
                    onClick={() => toggle.mutate({ id: c.id, active: true })}
                  >
                    현재 반에 추가
                  </Button>
                </Row>
              ))}
            </ul>
          )}
        </section>
      )}

      <NewChildDialog open={open} onClose={() => setOpen(false)} />
    </div>
  )
}

function Row({ child, children }: { child: Child; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3 px-4 py-2.5">
      <Link to={`/children/${child.id}`} className="flex min-w-0 flex-1 items-center gap-3 hover:underline">
        <ChildName child={child} size={32} className="font-medium" />
        <span className="text-sm text-muted-foreground">{child.short_name}</span>
        {child.sex && <span className="text-sm text-muted-foreground">{child.sex}</span>}
      </Link>
      <StatusBadge status={child.status} />
      {children}
    </li>
  )
}
