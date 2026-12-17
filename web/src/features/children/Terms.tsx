import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ChevronRight, Plus, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ChildName } from '@/components/ChildName'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import {
  api,
  useChildren,
  useCurrentTerm,
  useRefreshPeople,
  useTerm,
  useTerms,
  type Activity,
  type AgeGroup,
  type Term,
  type TermDetail,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { dayBefore, koDate, period, todayStr } from './util'

export function Terms() {
  const current = useCurrentTerm()
  const terms = useTerms()
  const [newOpen, setNewOpen] = useState(false)
  const past = (terms.data ?? []).filter((t) => !t.is_current)

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <div className="flex items-start justify-between gap-4">
        <h1 className="text-xl font-semibold tracking-tight">반 관리</h1>
        <Button size="sm" onClick={() => setNewOpen(true)}>
          새 반 만들기
        </Button>
      </div>

      {current.isSuccess &&
        (current.data ? (
          <CurrentTermCard key={current.data.id} term={current.data} />
        ) : (
          <div className="mt-6 rounded-lg border border-dashed border-border p-6 text-center">
            <p className="text-sm font-medium">현재 반이 없습니다</p>
            <p className="mt-1 text-sm text-muted-foreground">반을 만들어야 아이를 등록할 수 있습니다.</p>
          </div>
        ))}

      {past.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-2.5 text-sm font-semibold">지난 반</h2>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {past.map((t) => (
              <PastTerm key={t.id} term={t} />
            ))}
          </ul>
        </section>
      )}

      <NewTermDialog open={newOpen} onClose={() => setNewOpen(false)} current={current.data ?? null} />
    </div>
  )
}

function CurrentTermCard({ term }: { term: TermDetail }) {
  const [endOpen, setEndOpen] = useState(false)

  return (
    <section className="mt-6 rounded-lg border border-border p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-xs text-muted-foreground">현재 반</div>
          <h2 className="text-lg font-semibold tracking-tight">{term.name}</h2>
        </div>
        <Button size="sm" variant="outline" className="text-destructive" onClick={() => setEndOpen(true)}>
          <Trash2 className="size-4" aria-hidden />
          반 끝내기
        </Button>
      </div>
      <dl className="mt-3 grid grid-cols-[6rem_1fr] gap-y-1.5 text-sm">
        <dt className="text-muted-foreground">연령</dt>
        <dd>
          {term.age_group} <span className="text-xs text-muted-foreground">(만든 뒤 바꿀 수 없음)</span>
        </dd>
        <dt className="text-muted-foreground">시작일</dt>
        <dd>{koDate(term.start_date, true)}</dd>
        <dt className="text-muted-foreground">아이</dt>
        <dd>
          {term.child_count}명 <span className="text-xs text-muted-foreground">(활성 {term.active_count}명)</span>
        </dd>
      </dl>

      <ActivitiesEditor term={term} />

      <TermChildren term={term} />

      <EndDialog term={term} open={endOpen} onClose={() => setEndOpen(false)} />
    </section>
  )
}

/** 이 반에 속한 아이. 누르면 아이 정보로 간다. */
function TermChildren({ term }: { term: TermDetail }) {
  return (
    <section className="mt-6 border-t border-border pt-5">
      <h3 className="mb-2 text-sm font-semibold">이 반의 아이</h3>
      {term.children.length === 0 ? (
        <p className="text-sm text-muted-foreground">이 반에 속한 아이가 없습니다.</p>
      ) : (
        <ul className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
          {term.children.map((c) => (
            <li key={c.id}>
              <Link
                to={`/children/${c.id}`}
                className={cn(
                  'flex items-center rounded-md px-2 py-1 transition-colors hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
                  c.left_on && 'opacity-60',
                )}
              >
                <ChildName child={c} size={24} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const KIND_LABEL: Record<Activity['kind'], string> = { special: '특별활동', regular: '그 밖의 정기 활동' }

/** 정기 활동 목록 편집(현재 반만). 이름 · 설명 · 종류를 줄마다 고친다. */
function ActivitiesEditor({ term }: { term: TermDetail }) {
  const refresh = useRefreshPeople()
  const saved = term.activities ?? []
  const [rows, setRows] = useState<Activity[]>(saved.map((a) => ({ name: a.name, desc: a.desc ?? '', kind: a.kind })))
  const cleaned = rows
    .map((r) => ({ name: r.name.trim(), desc: (r.desc ?? '').trim(), kind: r.kind }))
    .filter((r) => r.name || r.desc)
  const missingName = cleaned.some((r) => !r.name)
  const norm = (list: Activity[]) => JSON.stringify(list.map((a) => [a.name, a.desc ?? '', a.kind]))
  const dirty = norm(cleaned) !== norm(saved)
  const save = useMutation({
    mutationFn: () => api.patch(`/api/terms/${term.id}`, { activities: cleaned }),
    onSuccess: async () => {
      await refresh()
    },
  })
  function update(i: number, patch: Partial<Activity>) {
    save.reset()
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  }

  return (
    <form
      className="mt-6 border-t border-border pt-5"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <h3 className="mb-1 text-sm font-semibold">정기 활동</h3>
      <p className="mb-3 text-xs text-muted-foreground">
        요일별 칸은 날짜별 일지 끝에 붙는 특별활동 문장이고, 이 정기 활동 목록은 알림장·기록 뽑기에 주는 반 정보입니다.
      </p>
      {rows.length === 0 && <p className="mb-2 text-sm text-muted-foreground">등록된 정기 활동이 없습니다.</p>}
      <ul className="grid gap-2">
        {rows.map((r, i) => (
          <li key={i} className="grid grid-cols-[10rem_1fr_11rem_auto] items-center gap-2">
            <Input
              value={r.name}
              onChange={(e) => update(i, { name: e.target.value })}
              placeholder="이름"
              aria-label={`정기 활동 ${i + 1} 이름`}
            />
            <Input
              value={r.desc ?? ''}
              onChange={(e) => update(i, { desc: e.target.value })}
              placeholder="설명 (선택)"
              aria-label={`정기 활동 ${i + 1} 설명`}
            />
            <select
              value={r.kind}
              onChange={(e) => update(i, { kind: e.target.value as Activity['kind'] })}
              aria-label={`정기 활동 ${i + 1} 종류`}
              className="h-9 rounded-md border border-input bg-background px-2 text-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <option value="special">{KIND_LABEL.special}</option>
              <option value="regular">{KIND_LABEL.regular}</option>
            </select>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`정기 활동 ${i + 1} 지우기`}
              onClick={() => {
                save.reset()
                setRows(rows.filter((_, j) => j !== i))
              }}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
      <ErrorText>{missingName ? '이름이 빈 정기 활동이 있습니다.' : save.error?.message}</ErrorText>
      <div className="mt-3 flex gap-2">
        <Button size="sm" variant="outline" onClick={() => setRows([...rows, { name: '', desc: '', kind: 'special' }])}>
          <Plus className="size-3.5" aria-hidden />
          활동 더하기
        </Button>
        <Button type="submit" size="sm" disabled={!dirty || missingName || save.isPending}>
          저장
        </Button>
      </div>
    </form>
  )
}

function EndDialog({ term, open, onClose }: { term: TermDetail; open: boolean; onClose: () => void }) {
  const refresh = useRefreshPeople()
  const [date, setDate] = useState(todayStr())
  const [confirm, setConfirm] = useState(false)
  const end = useMutation({
    mutationFn: () => api.post(`/api/terms/${term.id}/end`, { end_date: date }),
    onSuccess: async () => {
      await refresh()
      onClose()
    },
  })
  function close() {
    setConfirm(false)
    end.reset()
    onClose()
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      title="반 끝내기"
      description="끝낸 반은 읽기만 되고 다시 열 수 없습니다. 끝낸 뒤에는 새 반을 만들어야 아이를 등록할 수 있습니다."
    >
      <Field label="끝나는 날">
        <Input type="date" value={date} min={term.start_date} onChange={(e) => { setDate(e.target.value); setConfirm(false) }} />
      </Field>
      {confirm && (
        <p className="text-sm">
          <span className="font-medium">{term.name}</span>을(를) {date ? koDate(date, true) : ''}에 끝냅니다. 계속할까요?
        </p>
      )}
      <ErrorText>{end.error?.message}</ErrorText>
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={close}>
          취소
        </Button>
        {confirm ? (
          <Button variant="destructive" disabled={end.isPending || !date} onClick={() => end.mutate()}>
            끝내기
          </Button>
        ) : (
          <Button disabled={!date} onClick={() => setConfirm(true)}>
            다음
          </Button>
        )}
      </div>
    </Dialog>
  )
}

function PastTerm({ term }: { term: Term }) {
  const [open, setOpen] = useState(false)
  const detail = useTerm(open ? term.id : null)
  return (
    <li>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm hover:bg-accent/50"
      >
        <ChevronRight className={cn('size-4 text-muted-foreground transition-transform', open && 'rotate-90')} aria-hidden />
        <span className="font-medium">{term.name}</span>
        <span className="text-muted-foreground">{term.age_group}</span>
        <span className="text-muted-foreground">{period(term.start_date, term.end_date)}</span>
        <span className="ml-auto text-xs text-muted-foreground">아이 {term.child_count}명</span>
      </button>
      {open && (
        <div className="border-t border-border bg-muted/40 px-4 py-3">
          {detail.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
          {detail.isError && <ErrorText>{detail.error.message}</ErrorText>}
          {detail.data && (
            <>
              <ul className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
                {detail.data.children.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-2">
                    <ChildName child={c} size={22} />
                    <span className="text-xs text-muted-foreground">
                      {koDate(c.joined_on)}
                      {c.left_on ? ` ~ ${koDate(c.left_on)}` : ''}
                    </span>
                  </li>
                ))}
              </ul>
              {detail.data.children.length === 0 && <p className="text-sm text-muted-foreground">아이가 없었습니다.</p>}
              {(detail.data.activities ?? []).length > 0 && (
                <p className="mt-3 text-xs text-muted-foreground">
                  정기 활동:{' '}
                  {(detail.data.activities ?? [])
                    .map((a) => `${a.name}${a.desc ? `(${a.desc})` : ''} · ${KIND_LABEL[a.kind]}`)
                    .join(', ')}
                </p>
              )}
            </>
          )}
        </div>
      )}
    </li>
  )
}

function NewTermDialog({ open, onClose, current }: { open: boolean; onClose: () => void; current: TermDetail | null }) {
  return (
    <Dialog open={open} onClose={onClose} title="새 반 만들기" className="w-[32rem]">
      <NewTermForm onClose={onClose} current={current} />
    </Dialog>
  )
}

function NewTermForm({ onClose, current }: { onClose: () => void; current: TermDetail | null }) {
  const refresh = useRefreshPeople()
  const all = useChildren('all')
  const [name, setName] = useState('')
  const [age, setAge] = useState<AgeGroup>('2세')
  const [start, setStart] = useState(todayStr())
  // null이면 "현재 반의 활성 아이"를 기본으로 보인다(사용자가 한 번이라도 고르면 그 선택을 쓴다)
  const [picked, setPicked] = useState<Set<number> | null>(null)
  const children = all.data ?? []
  const selected = picked ?? new Set(children.filter((c) => c.status === 'active').map((c) => c.id))

  function toggle(id: number) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  const create = useMutation({
    mutationFn: () =>
      api.post('/api/terms', { name, age_group: age, start_date: start, child_ids: [...selected] }),
    onSuccess: async () => {
      await refresh()
      onClose()
    },
  })

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        create.mutate()
      }}
    >
      <Field label="이름">
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 2027 예시반" autoFocus required />
      </Field>
      <fieldset className="grid gap-1.5 text-sm">
        <legend className="mb-1.5 font-medium">연령</legend>
        <div className="flex gap-4">
          {(['0~1세', '2세'] as AgeGroup[]).map((a) => (
            <label key={a} className="flex items-center gap-1.5">
              <input type="radio" name="age" checked={age === a} onChange={() => setAge(a)} />
              {a}
            </label>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">만든 뒤에는 바꿀 수 없습니다. 표준보육과정 연령 기준이 됩니다.</span>
      </fieldset>
      <Field label="시작일">
        <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
      </Field>
      {current && start && (
        <p className="rounded-md bg-muted px-3 py-2 text-sm">
          지금 반(<span className="font-medium">{current.name}</span>)은 {koDate(dayBefore(start), true)}에 끝납니다
          (시작 전날).
        </p>
      )}
      <div className="grid gap-1.5 text-sm">
        <div className="font-medium">
          이어서 다닐 아이 <span className="font-normal text-muted-foreground">({selected.size}명 선택)</span>
        </div>
        {children.length === 0 ? (
          <p className="text-muted-foreground">등록된 아이가 없습니다. 반을 만든 뒤 아이를 등록하세요.</p>
        ) : (
          <ul className="max-h-56 divide-y divide-border overflow-y-auto rounded-md border border-border">
            {children.map((c) => (
              <li key={c.id}>
                <label className="flex cursor-pointer items-center gap-3 px-3 py-1.5 hover:bg-accent/50">
                  <input type="checkbox" checked={selected.has(c.id)} onChange={() => toggle(c.id)} />
                  <ChildName child={c} size={22} className="flex-1" />
                  <span className="text-xs text-muted-foreground">
                    {c.status === 'active' ? '활성' : c.status === 'inactive' ? '비활성' : '지난 반'}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </div>
      <ErrorText>{create.error?.message}</ErrorText>
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={create.isPending || !name.trim() || !start}>
          만들기
        </Button>
      </div>
    </form>
  )
}
