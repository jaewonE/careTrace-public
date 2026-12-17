import { useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Trash2, X } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ChildAvatar } from '@/components/ChildAvatar'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { api, useChild, useRefreshPeople, type ChildDetail as ChildDetailData } from '@/lib/api'
import { ChildDocumentsSection, ChildProfileSection } from './ChildRecords'
import { StatusBadge } from './StatusBadge'
import { koDate, period, todayStr } from './util'

export function ChildDetail() {
  const id = Number(useParams().id)
  const q = useChild(id)
  if (q.isPending) return <div className="mx-auto max-w-[1152px] px-10 py-10 text-sm text-muted-foreground">불러오는 중…</div>
  if (q.isError)
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <ErrorText>{q.error.message}</ErrorText>
        <Link to="/children" className="mt-3 inline-block text-sm underline">
          아이 목록으로
        </Link>
      </div>
    )
  return <Detail child={q.data} />
}

function Detail({ child }: { child: ChildDetailData }) {
  const refresh = useRefreshPeople()
  const fileRef = useRef<HTMLInputElement>(null)
  const [editing, setEditing] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const photo = useMutation({
    mutationFn: (file: File | null) => {
      if (!file) return api.delete(`/api/children/${child.id}/photo`)
      const fd = new FormData()
      fd.append('file', file)
      return api.put(`/api/children/${child.id}/photo`, fd)
    },
    onSuccess: refresh,
  })
  const active = useMutation({
    mutationFn: (a: boolean) => api.post(`/api/children/${child.id}/active`, { active: a }),
    onSuccess: refresh,
  })

  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <div className="flex items-start gap-5">
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          title="사진 바꾸기"
          className="rounded-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          <ChildAvatar child={child} size={96} />
        </button>
        <input
          ref={fileRef}
          type="file"
          hidden
          accept="image/jpeg,image/png,image/webp"
          onChange={(e) => {
            const f = e.target.files?.[0]
            e.target.value = ''
            if (f) photo.mutate(f)
          }}
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight">{child.name}</h1>
            <StatusBadge status={child.status} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">부르는 이름 {child.short_name}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => fileRef.current?.click()} disabled={photo.isPending}>
              {child.has_photo ? '사진 바꾸기' : '사진 올리기'}
            </Button>
            {child.has_photo && (
              <Button size="sm" variant="ghost" onClick={() => photo.mutate(null)} disabled={photo.isPending}>
                사진 지우기
              </Button>
            )}
          </div>
          <ErrorText>{photo.error?.message}</ErrorText>
        </div>
      </div>

      <Section title="기본 정보">
        {editing ? (
          <EditForm child={child} onDone={() => setEditing(false)} />
        ) : (
          <div className="flex items-start justify-between gap-4">
            <dl className="grid grid-cols-[6rem_1fr] gap-y-1.5 text-sm">
              <dt className="text-muted-foreground">이름</dt>
              <dd>{child.name}</dd>
              <dt className="text-muted-foreground">부르는 이름</dt>
              <dd>
                {child.short_name}
                <p className="text-xs text-muted-foreground">알림장·일지 글과 프롬프트에 쓰는 이름</p>
              </dd>
              <dt className="text-muted-foreground">성별</dt>
              <dd>{child.sex ?? '-'}</dd>
              <dt className="text-muted-foreground">생년월일</dt>
              <dd>{child.birth_date ? koDate(child.birth_date, true) : '-'}</dd>
            </dl>
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
              고치기
            </Button>
          </div>
        )}
      </Section>

      <Section
        title="속한 반"
        action={
          <>
            {child.status === 'active' ? (
              <Button size="sm" variant="outline" disabled={active.isPending} onClick={() => active.mutate(false)}>
                비활성으로
              </Button>
            ) : (
              <Button size="sm" variant="outline" disabled={active.isPending} onClick={() => active.mutate(true)}>
                {child.status === 'past' ? '현재 반에 추가' : '활성으로'}
              </Button>
            )}
          </>
        }
      >
        <ErrorText>{active.error?.message}</ErrorText>
        {child.terms.length === 0 ? (
          <p className="text-sm text-muted-foreground">속한 반이 없습니다.</p>
        ) : (
          <ul className="divide-y divide-border rounded-lg border border-border text-sm">
            {child.terms.map((t) => (
              <li key={t.term_id} className="flex items-baseline gap-3 px-4 py-2">
                <span className="font-medium">{t.name}</span>
                <span className="text-muted-foreground">{t.age_group}</span>
                <span className="text-muted-foreground">{period(t.start_date, t.end_date)}</span>
                <span className="ml-auto text-xs text-muted-foreground">
                  {koDate(t.joined_on)} 합류{t.left_on ? ` · ${koDate(t.left_on)} 비활성` : ''}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="결석·휴가">
        <Absences child={child} />
      </Section>

      <Section title="기록 요약">
        <ChildProfileSection id={child.id} />
      </Section>
      <Section title="관련 문서">
        <ChildDocumentsSection id={child.id} />
      </Section>

      <div className="mt-10 border-t border-border pt-6">
        <Button variant="outline" className="text-destructive" onClick={() => setConfirmDelete(true)}>
          <Trash2 className="size-4" aria-hidden />
          아이 삭제
        </Button>
      </div>
      <DeleteDialog child={child} open={confirmDelete} onClose={() => setConfirmDelete(false)} />
    </div>
  )
}

function Section({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="mt-8">
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

function EditForm({ child, onDone }: { child: ChildDetailData; onDone: () => void }) {
  const refresh = useRefreshPeople()
  const [name, setName] = useState(child.name)
  const [shortName, setShortName] = useState(child.short_name)
  const [sex, setSex] = useState(child.sex ?? '')
  const [birth, setBirth] = useState(child.birth_date ?? '')
  const save = useMutation({
    mutationFn: () =>
      api.patch(`/api/children/${child.id}`, {
        name,
        short_name: shortName,
        sex: sex || null,
        birth_date: birth || null,
      }),
    onSuccess: async () => {
      await refresh()
      onDone()
    },
  })
  return (
    <form
      className="grid max-w-md gap-3"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <Field label="이름">
        <Input value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      <Field label="부르는 이름" hint="알림장·일지 글과 프롬프트에 쓰는 이름. 비우면 이름에서 성을 떼어 채웁니다.">
        <Input value={shortName} onChange={(e) => setShortName(e.target.value)} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="성별">
          <select
            value={sex}
            onChange={(e) => setSex(e.target.value)}
            className="h-9 rounded-md border border-input bg-background px-2 text-sm"
          >
            <option value="">선택 안 함</option>
            <option value="여">여</option>
            <option value="남">남</option>
          </select>
        </Field>
        <Field label="생년월일">
          <Input type="date" value={birth} onChange={(e) => setBirth(e.target.value)} />
        </Field>
      </div>
      <ErrorText>{save.error?.message}</ErrorText>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending || !name.trim()}>
          저장
        </Button>
        <Button size="sm" variant="outline" onClick={onDone}>
          취소
        </Button>
      </div>
    </form>
  )
}

function Absences({ child }: { child: ChildDetailData }) {
  const refresh = useRefreshPeople()
  const [date, setDate] = useState(todayStr())
  const [reason, setReason] = useState('')
  const add = useMutation({
    mutationFn: () => api.post(`/api/children/${child.id}/absences`, { date, reason }),
    onSuccess: async () => {
      setReason('')
      await refresh()
    },
  })
  const remove = useMutation({
    mutationFn: (d: string) => api.delete(`/api/children/${child.id}/absences/${d}`),
    onSuccess: refresh,
  })
  const [removing, setRemoving] = useState<string | null>(null)
  return (
    <div className="grid gap-3">
      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title="결석·휴가 기록 지우기"
        description={`${removing ? koDate(removing, true) : ''} 기록을 지웁니다. 되돌릴 수 없습니다.`}
      >
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setRemoving(null)}>
            취소
          </Button>
          <Button
            variant="destructive"
            disabled={remove.isPending}
            onClick={() => removing && remove.mutate(removing, { onSettled: () => setRemoving(null) })}
          >
            삭제
          </Button>
        </div>
      </Dialog>
      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          add.mutate()
        }}
      >
        <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44" required />
        <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="사유 (예: 감기)" />
        <Button type="submit" size="sm" variant="outline" disabled={add.isPending || !date}>
          추가
        </Button>
      </form>
      <ErrorText>{add.error?.message || remove.error?.message}</ErrorText>
      {child.absences.length === 0 ? (
        <p className="text-sm text-muted-foreground">결석 기록이 없습니다. 같은 날짜를 다시 추가하면 사유가 바뀝니다.</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border text-sm">
          {child.absences.map((a) => (
            <li key={a.date} className="flex items-center gap-3 px-4 py-2">
              <span className="w-40 shrink-0 whitespace-nowrap tabular-nums">{koDate(a.date, true)}</span>
              <span className="flex-1 text-muted-foreground">{a.reason || '-'}</span>
              <button
                type="button"
                aria-label={`${a.date} 결석 지우기`}
                onClick={() => setRemoving(a.date)}
                className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
              >
                <X className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function DeleteDialog({ child, open, onClose }: { child: ChildDetailData; open: boolean; onClose: () => void }) {
  const refresh = useRefreshPeople()
  const navigate = useNavigate()
  const del = useMutation({
    mutationFn: () => api.delete(`/api/children/${child.id}`),
    onSuccess: async () => {
      navigate('/children')
      await refresh()
    },
  })
  const blocked = del.isError && (del.error as { status?: number }).status === 409
  return (
    <Dialog
      open={open}
      onClose={() => {
        del.reset()
        onClose()
      }}
      title={`${child.name} 삭제`}
      description="삭제하면 되돌릴 수 없습니다. 결석 기록과 사진도 함께 지워집니다."
    >
      <ErrorText>{del.error?.message}</ErrorText>
      <div className="flex justify-end gap-2">
        <Button
          variant="outline"
          onClick={() => {
            del.reset()
            onClose()
          }}
        >
          {blocked ? '닫기' : '취소'}
        </Button>
        {!blocked && (
          <Button variant="destructive" disabled={del.isPending} onClick={() => del.mutate()}>
            삭제
          </Button>
        )}
      </div>
    </Dialog>
  )
}
