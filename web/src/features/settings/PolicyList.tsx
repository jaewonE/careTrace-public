import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { AutoTextarea } from '@/components/AutoTextarea'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import {
  usePolicy,
  usePolicyRestore,
  usePolicyVersions,
  useRevisions,
  useStartRevision,
  type PolicyDoc,
  type PolicyKind,
  type PolicyKindItem,
  type PolicyVersionRef,
  type Recommend,
  type RevisionStatus,
} from '@/lib/api'
import { dateTime } from '@/lib/date'

export const STATUS_TEXT: Record<RevisionStatus, string> = { proposed: '제안됨', applied: '적용함', discarded: '버림' }
export const RECOMMEND_TEXT: Record<Recommend, string> = { apply: '적용 권고', revise: '다시 고치기 권고', discard: '버리기 권고' }
export const DOC_NAME: Record<PolicyDoc, string> = {
  notice: '알림장',
  journal_daily: '날짜별 일지',
  journal_weekly: '주간 일지',
  observation: '관찰일지',
}
export const KIND_NAME: Record<PolicyKind, string> = { policy: '어린이집 방침', style: '교사 문체' }
export const versionText = (v: PolicyVersionRef) => (v === 'default' ? '기본' : `판 ${v}`)

export function PolicyList() {
  const policy = usePolicy()
  return (
    <div className="mx-auto max-w-[1152px] px-10 py-10">
      <h1 className="text-xl font-semibold tracking-tight">정책 개정</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        어린이집 방침과 교사 문체를 의견으로 고칩니다. 지난 기록으로 시험해 본 뒤 적용합니다.
      </p>
      {policy.isPending && <p className="mt-6 text-sm text-muted-foreground">불러오는 중…</p>}
      {policy.isError && <ErrorText>{policy.error.message}</ErrorText>}
      {policy.data?.docs.map((d) => (
        <section key={d.doc} className="mt-8">
          <h2 className="text-sm font-medium">{d.name}</h2>
          <div className="mt-3 grid gap-3">
            {d.kinds.map((k) => (
              <KindCard key={k.kind} doc={d.doc} item={k} />
            ))}
          </div>
        </section>
      ))}
      <Recent />
    </div>
  )
}

function KindCard({ doc, item }: { doc: PolicyDoc; item: PolicyKindItem }) {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [revising, setRevising] = useState(false)
  const [history, setHistory] = useState(false)
  const [request, setRequest] = useState('')
  const [rebaseline, setRebaseline] = useState(false)
  const start = useStartRevision()

  const submit = () =>
    start.mutate(
      { doc, kind: item.kind, request: request.trim(), rebaseline },
      { onSuccess: (r) => navigate(`/settings/policy/${r.revision_id}`) },
    )

  return (
    <div className="rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">{item.name}</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {versionText(item.version)}
            {item.updated_at ? ` · ${dateTime(item.updated_at)} 바뀜` : ' · 고친 적 없음'}
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setHistory((v) => !v)} aria-expanded={history}>
            판 기록
          </Button>
          <Button size="sm" variant="outline" onClick={() => setRevising((v) => !v)} aria-expanded={revising}>
            고치기
          </Button>
        </div>
      </div>

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="mt-2 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
        본문 {open ? '접기' : '펼치기'}
      </button>
      {open && (
        <pre className="mt-2 max-h-80 overflow-auto rounded-md bg-muted/50 p-3 text-xs leading-relaxed whitespace-pre-wrap">
          {item.body || '(비어 있음)'}
        </pre>
      )}

      {revising && (
        <div className="mt-3 grid gap-2 border-t border-border pt-3">
          <label className="grid gap-1.5 text-sm">
            <span className="font-medium">어떻게 고칠까요?</span>
            <AutoTextarea
              value={request}
              onChange={(e) => setRequest(e.target.value)}
              minRows={3}
              placeholder="예: 놀이 장면은 아이가 한 말을 먼저 쓰고 짧게 마무리해 주세요."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={rebaseline} onChange={(e) => setRebaseline(e.target.checked)} />
            기준도 다시 만들기
            <span className="text-xs text-muted-foreground">(지금 블록으로 이전 글도 다시 만들어 흔들림을 가늠합니다. 호출이 두 배)</span>
          </label>
          <ErrorText>{start.error?.message}</ErrorText>
          <div className="flex gap-2">
            <Button size="sm" disabled={!request.trim() || start.isPending} onClick={submit}>
              개정 시작
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setRevising(false)}>
              닫기
            </Button>
          </div>
        </div>
      )}

      {history && <Versions doc={doc} kind={item.kind} current={item.version} />}
    </div>
  )
}

function Versions({ doc, kind, current }: { doc: PolicyDoc; kind: PolicyKind; current: PolicyVersionRef }) {
  const q = usePolicyVersions(doc, kind)
  const restore = usePolicyRestore(doc, kind)
  const [view, setView] = useState<PolicyVersionRef | null>(null)
  const [confirm, setConfirm] = useState<PolicyVersionRef | null>(null)

  const rows: { ref: PolicyVersionRef; body: string; meta: string }[] = q.data
    ? [
        ...q.data.versions.map((v) => ({
          ref: v.version as PolicyVersionRef,
          body: v.body,
          meta: `${dateTime(v.created_at)}${v.reason ? ` · ${v.reason}` : ''}`,
        })),
        { ref: 'default', body: q.data.default_body, meta: '처음 상태' },
      ]
    : []
  const shown = rows.find((r) => r.ref === view)

  return (
    <div className="mt-3 border-t border-border pt-3">
      {q.isPending && <p className="text-sm text-muted-foreground">불러오는 중…</p>}
      {q.isError && <ErrorText>{q.error.message}</ErrorText>}
      <ul className="divide-y divide-border rounded-md border border-border text-sm">
        {rows.map((r) => (
          <li key={String(r.ref)} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <div className="min-w-0">
              <span className="font-medium">{versionText(r.ref)}</span>
              {r.ref === current && <span className="ml-1.5 text-xs text-muted-foreground">(지금)</span>}
              <span className="block truncate text-xs text-muted-foreground">{r.meta}</span>
            </div>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setView(view === r.ref ? null : r.ref)}>
                {view === r.ref ? '접기' : '보기'}
              </Button>
              {r.ref !== current && (
                <Button size="sm" variant="outline" onClick={() => setConfirm(r.ref)}>
                  되돌리기
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {shown && (
        <pre className="mt-2 max-h-80 overflow-auto rounded-md bg-muted/50 p-3 text-xs leading-relaxed whitespace-pre-wrap">
          {shown.body || '(비어 있음)'}
        </pre>
      )}
      {confirm !== null && (
        <Dialog
          open
          onClose={() => {
            setConfirm(null)
            restore.reset()
          }}
          title={`${versionText(confirm)}으로 되돌릴까요?`}
          description="되돌린 것도 새 판이 됩니다. 지금 판은 기록에 남습니다."
        >
          <ErrorText>{restore.error?.message}</ErrorText>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirm(null)}>
              취소
            </Button>
            <Button disabled={restore.isPending} onClick={() => restore.mutate(confirm, { onSuccess: () => setConfirm(null) })}>
              되돌리기
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

function Recent() {
  const q = useRevisions(15)
  return (
    <section className="mt-10">
      <h2 className="text-sm font-medium">최근 제안</h2>
      {q.isPending && <p className="mt-3 text-sm text-muted-foreground">불러오는 중…</p>}
      {q.isError && <ErrorText>{q.error.message}</ErrorText>}
      {q.data && q.data.revisions.length === 0 && <p className="mt-3 text-sm text-muted-foreground">아직 제안이 없습니다.</p>}
      {q.data && q.data.revisions.length > 0 && (
        <ul className="mt-3 divide-y divide-border rounded-lg border border-border">
          {q.data.revisions.map((r) => (
            <li key={r.id}>
              <Link to={`/settings/policy/${r.id}`} className="grid gap-0.5 px-4 py-2.5 text-sm hover:bg-accent/50">
                <span className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium">
                    {DOC_NAME[r.doc]} · {KIND_NAME[r.kind]}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {STATUS_TEXT[r.status]}
                    {r.change === false && ' · 바꾸지 않음'}
                    {r.recommend && ` · ${RECOMMEND_TEXT[r.recommend]}`}
                  </span>
                  <span className="ml-auto text-xs text-muted-foreground">{dateTime(r.created_at)}</span>
                </span>
                <span className="truncate text-xs text-muted-foreground">{r.request.split('\n').pop()}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
