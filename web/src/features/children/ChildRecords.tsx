import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ErrorText } from '@/components/ui/dialog'
import {
  useChildDocuments,
  useChildProfile,
  type ChildProfile,
  type ProfileRecent,
  type RelatedType,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { koDate } from './util'

const EMPTY = '기록이 없습니다'

function Box({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border">
      <h3 className="border-b border-border px-4 py-2 text-[13px] font-medium text-muted-foreground">{title}</h3>
      <div className="px-4 py-1">{children}</div>
    </div>
  )
}

function Empty() {
  return <p className="py-2 text-sm text-muted-foreground">{EMPTY}</p>
}

function Scene({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  return (
    <button
      type="button"
      aria-expanded={open}
      onClick={() => setOpen(!open)}
      className={cn('block w-full text-left text-sm whitespace-pre-wrap', !open && 'line-clamp-2')}
    >
      {text}
    </button>
  )
}

function recentLabel(r: ProfileRecent) {
  if (r.kind === 'routine') return '일상'
  if (r.kind === 'home') return '가정'
  return r.play_name ?? '놀이'
}

export function ChildProfileSection({ id }: { id: number }) {
  const q = useChildProfile(id)
  if (q.isPending) return <p className="text-sm text-muted-foreground">불러오는 중…</p>
  if (q.isError) return <ErrorText>{q.error.message}</ErrorText>
  return <ProfileBody p={q.data} />
}

function ProfileBody({ p }: { p: ChildProfile }) {
  const c = p.counts
  const none = c.observations + c.interpretations + c.absences === 0
  const span =
    c.first_date && c.last_date ? `${koDate(c.first_date, true)} ~ ${koDate(c.last_date, true)}` : '기간 없음'
  const max = Math.max(1, ...p.areas.map((a) => a.count))
  return (
    <div className="grid gap-3">
      <p className="text-sm tabular-nums">
        관찰 {c.observations}개 · {c.days}일 · 해석 {c.interpretations}개 · 결석 {c.absences}일 · {span}
      </p>
      {none ? (
        <p className="text-sm text-muted-foreground">아직 이 아이의 기록이 없습니다. 알림장을 쓰면 여기에 모입니다.</p>
      ) : (
        <>
          <Box title="최근 모습">
            {p.recent.length === 0 ? (
              <Empty />
            ) : (
              <ul className="divide-y divide-border">
                {p.recent.map((r, i) => (
                  <li key={i} className="grid grid-cols-[5.5rem_7rem_1fr] gap-3 py-2">
                    <span className="text-sm text-muted-foreground tabular-nums">{koDate(r.date)}</span>
                    <span className={cn('text-sm', r.kind !== 'play' && 'text-muted-foreground')}>{recentLabel(r)}</span>
                    <Scene text={r.scene} />
                  </li>
                ))}
              </ul>
            )}
          </Box>
          <Box title="자주 한 놀이">
            {p.plays.length === 0 ? (
              <Empty />
            ) : (
              <ul className="divide-y divide-border">
                {p.plays.map((x) => (
                  <li key={x.name} className="flex items-baseline gap-3 py-2 text-sm">
                    <span className="flex-1">{x.name}</span>
                    <span className="text-xs text-muted-foreground">마지막 {koDate(x.last_date)}</span>
                    <span className="w-10 text-right tabular-nums">{x.count}번</span>
                  </li>
                ))}
              </ul>
            )}
          </Box>
          <Box title="영역별 기록">
            {p.areas.length === 0 ? (
              <Empty />
            ) : (
              <ul className="py-1">
                {p.areas.map((a) => (
                  <li key={a.area} className="grid grid-cols-[8rem_1fr_2rem] items-center gap-3 py-1 text-sm">
                    <span>{a.area}</span>
                    <span className="h-2 rounded-sm bg-muted" aria-hidden>
                      <span className="block h-2 rounded-sm bg-primary/70" style={{ width: `${(a.count / max) * 100}%` }} />
                    </span>
                    <span className="text-right tabular-nums">{a.count}</span>
                  </li>
                ))}
              </ul>
            )}
          </Box>
          <Box title="변화">
            {p.changes.length === 0 ? (
              <Empty />
            ) : (
              <ul className="divide-y divide-border">
                {p.changes.map((x, i) => (
                  <li key={i} className="grid grid-cols-[5.5rem_4.5rem_1fr] gap-3 py-2 text-sm">
                    <span className="text-muted-foreground tabular-nums">{koDate(x.date)}</span>
                    <span>
                      <span className="rounded-full border border-border px-2 py-0.5 text-xs">
                        {x.change === 'first' ? '처음 보임' : '넓어짐'}
                      </span>
                    </span>
                    <Scene text={x.text} />
                  </li>
                ))}
              </ul>
            )}
          </Box>
          <Box title="가정에서">
            {p.home.length === 0 ? (
              <Empty />
            ) : (
              <ul className="divide-y divide-border">
                {p.home.map((x, i) => (
                  <li key={i} className="grid grid-cols-[5.5rem_1fr] gap-3 py-2">
                    <span className="text-sm text-muted-foreground tabular-nums">{koDate(x.date)}</span>
                    <Scene text={x.scene} />
                  </li>
                ))}
              </ul>
            )}
          </Box>
        </>
      )}
    </div>
  )
}

const FILTERS: { type: RelatedType | 'all'; label: string }[] = [
  { type: 'all', label: '전체' },
  { type: 'notice', label: '알림장' },
  { type: 'journal', label: '일지' },
  { type: 'observation', label: '관찰일지' },
  { type: 'memo', label: '메모' },
]

export function ChildDocumentsSection({ id }: { id: number }) {
  const q = useChildDocuments(id)
  const navigate = useNavigate()
  const [filter, setFilter] = useState<RelatedType | 'all'>('all')
  if (q.isPending) return <p className="text-sm text-muted-foreground">불러오는 중…</p>
  if (q.isError) return <ErrorText>{q.error.message}</ErrorText>
  const { items, counts } = q.data
  const total = items.length
  const shown = filter === 'all' ? items : items.filter((i) => i.type === filter)
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap gap-1.5">
        {FILTERS.map((f) => (
          <button
            key={f.type}
            type="button"
            aria-pressed={filter === f.type}
            onClick={() => setFilter(f.type)}
            className={cn(
              'rounded-full border px-3 py-1 text-[13px] transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
              filter === f.type ? 'border-primary bg-primary text-primary-foreground' : 'border-border hover:bg-accent',
            )}
          >
            {f.label} <span className="tabular-nums opacity-70">{f.type === 'all' ? total : counts[f.type]}</span>
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-muted-foreground">관련 문서가 없습니다.</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {shown.map((d) => (
            <li key={`${d.type}|${d.period}|${d.key}`}>
              <button
                type="button"
                onClick={() => navigate(d.path)}
                className="flex w-full items-baseline gap-3 px-4 py-2 text-left text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <span className="flex-1">{d.label}</span>
                <span className="text-xs text-muted-foreground">{d.reason}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
