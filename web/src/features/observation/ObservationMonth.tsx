import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { History } from 'lucide-react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { AutoTextarea } from '@/components/AutoTextarea'
import { ChildTabs, type ChildTab, type TabState } from '@/components/ChildTabs'
import { ElementCard } from '@/components/ElementCard'
import { Conflict, SaveState } from '@/components/FieldParts'
import { GenText } from '@/components/GenText'
import { ImageSlots } from '@/components/ImageSlots'
import { JobOverlay } from '@/components/JobOverlay'
import { JobProgress } from '@/components/JobProgress'
import { PageFrame } from '@/components/PageFrame'
import { HangulExportButton } from '@/components/HangulExportButton'
import { PageHeader } from '@/components/PageHeader'
import { Quiet } from '@/components/Quiet'
import { Row } from '@/components/RowLayout'
import { Tag } from '@/components/Tag'
import { VersionPanel } from '@/components/VersionPanel'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useElementSave } from '@/components/useElementSave'
import { useGenFlow } from '@/components/useGenFlow'
import { useAutoField } from '@/features/notice/useAutoField'
import {
  OBS_IMAGE_MAX,
  OBS_IMAGE_MAX_BYTES,
  useChildren,
  useDeleteObservationImage,
  useObservationGenerate,
  useObservationImages,
  useUploadObservationImages,
  useObservationMonth,
  type ObsCandidate,
  type ObsChild,
  type ObsGenerateBody,
  type ObsMonth,
  type ObsState,
} from '@/lib/api'
import { addMonths, shortDate } from '@/lib/date'
import { cn } from '@/lib/utils'

const isMonthStr = (s: string | undefined): s is string => !!s && /^\d{4}-(0[1-9]|1[0-2])$/.test(s)
const MAX_PICKS = 2

export function ObservationMonth() {
  const month = useParams().month
  if (!isMonthStr(month)) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">달 주소가 올바르지 않습니다.</p>
        <Link to="/observation" className="mt-2 inline-block text-sm underline">
          이번 달 관찰 일지로
        </Link>
      </div>
    )
  }
  return <Month key={month} month={month} />
}

// ---------- 화면 머리 ----------

function Head({
  month,
  data,
  all,
  child,
}: {
  month: string
  data?: ObsMonth
  /** 지금 고른 아이(한글 내보내기 주 동작의 대상) */
  child?: { id: number; name: string } | null
  /** 모두 만들기 단추(데이터가 있을 때만) */
  all?: { label: string; disabled: boolean; onClick: () => void }
}) {
  const navigate = useNavigate()
  const [versionsOpen, setVersionsOpen] = useState(false)
  const go = (m: string) => navigate(`/observation/${m}`)
  return (
    <>
      <PageHeader
        tight
        title={
          <Link to="/observation/list?view=month" title="달별 목록 보기" className="underline-offset-4 hover:underline">
            {data?.label ?? month}
          </Link>
        }
        prevLabel="이전 달"
        nextLabel="다음 달"
        onPrev={() => go(addMonths(month, -1))}
        onNext={() => go(addMonths(month, 1))}
        right={
          <>
            {all && (
              <Button size="sm" variant="outline" disabled={all.disabled} onClick={all.onClick}>
                {all.label}
              </Button>
            )}
            {data?.doc && (
              <Button size="sm" variant="outline" onClick={() => setVersionsOpen(true)}>
                <History className="size-3.5" aria-hidden />
                버전 v{data.doc.version}
              </Button>
            )}
            {data && (
              <HangulExportButton
                url={`/api/observation/${encodeURIComponent(month)}/hangul`}
                fallbackName={`관찰일지_${month}.zip`}
                {...(child
                  ? {
                      childIds: [child.id],
                      label: `${child.name} 한글로 내보내기`,
                      allItem: '모두 한글로 내보내기',
                    }
                  : {})}
              />
            )}
          </>
        }
      />
      <Quiet className="mb-6">{data?.term ? `${data.term.name} · ${data.term.age_group} · 아이마다 장면 ${data.scenes}개까지` : ' '}</Quiet>
      {data?.doc && <VersionPanel type="observation" period={month} open={versionsOpen} onClose={() => setVersionsOpen(false)} />}
    </>
  )
}

function Month({ month }: { month: string }) {
  const q = useObservationMonth(month)
  const data = q.data
  return (
    <PageFrame>
      {data ? (
        <Body month={month} data={data} />
      ) : (
        <>
          <Head month={month} />
          {q.isPending && <Quiet>불러오는 중…</Quiet>}
          {q.isError && (
            <div className="rounded-md bg-muted px-4 py-3 text-sm">
              <p>달 화면을 불러오지 못했습니다.</p>
              <p className="mt-1 text-xs text-muted-foreground">{q.error.message}</p>
              <Button size="sm" variant="outline" className="mt-2" onClick={() => void q.refetch()}>
                다시 불러오기
              </Button>
            </div>
          )}
        </>
      )}
    </PageFrame>
  )
}

// ---------- 본문 ----------

const sameSet = (a: number[], b: number[]) => a.length === b.length && a.every((x) => b.includes(x))
const sig = (ids: number[]) => ids.join(',')

function Body({ month, data }: { month: string; data: ObsMonth }) {
  const { hash } = useLocation()
  const [versionsOpen, setVersionsOpen] = useState(false)
  const gen = useObservationGenerate(month)
  const reqRef = useRef<ObsGenerateBody>({})
  const [targetName, setTargetName] = useState('')
  const flow = useGenFlow('observation', month, (overwrite) => gen.mutateAsync({ ...reqRef.current, overwrite }))
  const childList = useChildren('all')
  const byId = useMemo(() => new Map((childList.data ?? []).map((c) => [c.id, c])), [childList.data])

  // 선택한 아이: 주소의 #이름이 있으면 그 아이
  const [sel, setSel] = useState<number | null>(() => {
    let want = ''
    try {
      want = decodeURIComponent(hash.slice(1))
    } catch {
      want = hash.slice(1)
    }
    return data.children.find((c) => c.short_name === want || c.name === want)?.child_id ?? data.children[0]?.child_id ?? null
  })
  const cur = data.children.find((c) => c.child_id === sel) ?? data.children[0] ?? null

  // 아직 쓰지 않은 선택(장면 체크·맥락 글). base가 서버 값과 다르면(만든 뒤 등) 서버 값을 따른다.
  const [pickDraft, setPickDraft] = useState<Record<number, { base: string; ids: number[] }>>({})
  const [ctxDraft, setCtxDraft] = useState<Record<number, { base: string; text: string }>>({})

  const checkedOf = (c: ObsChild) => {
    const d = pickDraft[c.child_id]
    const base = sig(c.picked_ids)
    // 예전에 더 많이 골라 만든 아이도 화면·전송 모두 최대 MAX_PICKS개(앞에서부터)
    return (d && d.base === base ? d.ids : c.picked_ids.length > 0 ? c.picked_ids : c.auto_ids).slice(0, MAX_PICKS)
  }
  const ctxOf = (c: ObsChild) => {
    const d = ctxDraft[c.child_id]
    return d && d.base === c.context ? d.text : c.context
  }

  const hasResult = data.children.some((c) => c.state === 'written')
  const disabled = !data.can_generate || flow.busy

  // 화면에 둔 맥락(저장돼 있거나 적어 둔 것)은 모두 만들 때도 함께 보낸다
  function contextsOf(children: ObsChild[]) {
    const out: Record<string, string> = {}
    for (const c of children) {
      const t = ctxOf(c).trim()
      if (t) out[String(c.child_id)] = t
    }
    return Object.keys(out).length > 0 ? out : undefined
  }
  /** 화면에 보이는 장면 선택(고친 것 포함)을 아이마다 보낸다. 보내지 않으면 서버가 자동으로 다시 고른다 */
  function picksOf(children: ObsChild[]) {
    const out: Record<string, number[]> = {}
    for (const c of children) {
      const ids = checkedOf(c)
      if (c.candidates.length > 0 && ids.length > 0) out[String(c.child_id)] = ids
    }
    return Object.keys(out).length > 0 ? out : undefined
  }
  function startAll() {
    setTargetName('')
    reqRef.current = {
      picks: picksOf(data.children),
      contexts: contextsOf(data.children),
    }
    void flow.start()
  }
  function startOne(c: ObsChild, ids: number[], context: string) {
    const t = context.trim()
    setTargetName(c.name)
    reqRef.current = {
      children: [c.child_id],
      picks: { [String(c.child_id)]: ids },
      contexts: t ? { [String(c.child_id)]: t } : undefined,
    }
    void flow.start()
  }

  const noteFlush = useRef<(() => Promise<void>) | null>(null)
  // 만들기 전에 비고 칸의 남은 글을 저장한다(그 글이 [비고 메모] 입력이 된다)
  const start = (fn: () => void) => {
    void (noteFlush.current?.() ?? Promise.resolve()).then(fn)
  }

  const tabs: ChildTab[] = data.children.map((c) => {
    const state: TabState = c.state === 'written' ? 'normal' : c.state === 'none' ? 'none' : 'unwritten'
    const word =
      c.state === 'ready'
        ? '쓸 수 있음'
        : c.state === 'few'
          ? (c.few_reason ?? '기록이 적음')
          : c.state === 'none'
            ? '장면 없음'
            : undefined
    return {
      id: c.child_id,
      name: c.name,
      child: byId.get(c.child_id) ?? {
        id: c.child_id,
        name: c.name,
        has_photo: false,
        photo_version: 0,
      },
      state,
      word,
    }
  })

  return (
    <>
      <Head
        month={month}
        data={data}
        child={cur ? { id: cur.child_id, name: cur.name } : null}
        all={{
          label: hasResult ? '모두 다시 만들기' : '모두 만들기',
          disabled,
          onClick: () => start(startAll),
        }}
      />
      {!data.can_generate && data.reason && <Quiet className="mb-4">{data.reason}</Quiet>}
      <ErrorText>{flow.error}</ErrorText>
      {flow.progress && flow.running && (
        <JobOverlay
          job={flow.progress.job}
          title={
            targetName
              ? `${targetName} 관찰 일지 만드는 중`
              : flow.progress.job.steps.length > 1
                ? `관찰 일지 ${flow.progress.job.steps.length}명 만드는 중`
                : '관찰 일지 만드는 중'
          }
        />
      )}
      {flow.progress && !flow.running && (
        <div className="mb-4">
          <JobProgress {...flow.progress} />
        </div>
      )}
      {flow.lost && <p className="mb-4 text-sm text-destructive">작업 상태를 불러오지 못했습니다.</p>}

      {flow.confirm && (
        <Dialog
          open
          onClose={flow.closeConfirm}
          title="고친 글이 있습니다"
          description={`고친 글이 있습니다: ${flow.confirm.join(', ')}. 새로 만들면 새 버전이 되고 지금 글은 버전 기록에 남습니다.`}
        >
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={flow.closeConfirm}>
              취소
            </Button>
            <Button disabled={flow.busy} onClick={() => void flow.start(true)}>
              새로 만들기
            </Button>
          </div>
        </Dialog>
      )}

      {!cur ? (
        <Quiet>{data.term ? '이 달에 활동한 아이가 없습니다.' : (data.reason ?? '이 달이 속한 텀이 없습니다.')}</Quiet>
      ) : (
        <>
          <Row full>
            <div className="overflow-hidden rounded-lg border border-border">
              <ChildTabs tabs={tabs} value={cur.child_id} onChange={(id) => setSel(Number(id))} className="px-2" />
              <ScenesBox
                key={cur.child_id}
                child={cur}
                checked={checkedOf(cur)}
                onChecked={(ids) =>
                  setPickDraft((d) => ({
                    ...d,
                    [cur.child_id]: { base: sig(cur.picked_ids), ids },
                  }))
                }
                context={ctxOf(cur)}
                onContext={(text) =>
                  setCtxDraft((d) => ({
                    ...d,
                    [cur.child_id]: { base: cur.context, text },
                  }))
                }
                busy={flow.busy}
                onWrite={() => start(() => startOne(cur, checkedOf(cur), ctxOf(cur)))}
              />
            </div>
          </Row>

          <ChildDoc
            key={cur.child_id}
            month={month}
            child={cur}
            changed={cur.state === 'written' && !sameSet(checkedOf(cur), cur.picked_ids)}
            busy={flow.busy}
            registerFlush={(f) => (noteFlush.current = f)}
            onRewrite={() => start(() => startOne(cur, cur.picked_ids.slice(0, MAX_PICKS), cur.context))}
            onOpenVersions={() => setVersionsOpen(true)}
          />
        </>
      )}

      {data.doc && <VersionPanel type="observation" period={month} open={versionsOpen} onClose={() => setVersionsOpen(false)} />}
    </>
  )
}

// ---------- 첫 구획: 아이 요약 · 장면 후보 · 맥락 + 쓰기 ----------

const STATE_WORD: Record<ObsState, string> = {
  written: '작성됨',
  ready: '쓸 수 있음',
  few: '기록이 적음',
  none: '장면 없음',
}

function ScenesBox({
  child: c,
  checked,
  onChecked,
  context,
  onContext,
  busy,
  onWrite,
}: {
  child: ObsChild
  checked: number[]
  onChecked: (ids: number[]) => void
  context: string
  onContext: (text: string) => void
  busy: boolean
  onWrite: () => void
}) {
  const [open, setOpen] = useState<Set<number>>(new Set())
  const toggle = (id: number) =>
    onChecked(checked.includes(id) ? checked.filter((x) => x !== id) : checked.length >= MAX_PICKS ? checked : [...checked, id])
  const written = c.state === 'written'
  const wordCls = c.state === 'written' ? 'font-medium text-foreground' : 'text-muted-foreground'
  const word = c.state === 'few' ? (c.few_reason ?? STATE_WORD.few) : STATE_WORD[c.state]

  // 쓰기: 장면이 하나 이상이고, 아직 안 썼거나 장면을 바꿨거나 맥락이 마지막에 쓴 것과 다르면 켜진다
  const canUse = !busy && checked.length >= 1 && (!written || !sameSet(checked, c.picked_ids) || context.trim() !== c.context.trim())

  return (
    <div className="p-4">
      <p className="mb-2 text-[13px] leading-[19.5px] text-muted-foreground">
        {c.name} · <span className={wordCls}>{word}</span>
        {c.candidates.length > 0 && (
          <>
            {' '}
            · 고른 장면 {checked.length}개 · 후보 {c.candidates.length}개
          </>
        )}
      </p>

      {c.candidates.length === 0 ? (
        <Quiet>{c.state === 'none' ? '이 달에 고를 수 있는 놀이·일상 기록이 없습니다.' : `${c.few_reason ?? '기록이 적음'}`}</Quiet>
      ) : (
        <ul aria-label="장면 후보" className="flex flex-col">
          {c.candidates.map((p) => (
            <Candidate
              key={p.id}
              p={p}
              on={checked.includes(p.id)}
              full={!checked.includes(p.id) && checked.length >= MAX_PICKS}
              expanded={open.has(p.id)}
              onToggle={() => toggle(p.id)}
              onExpand={() =>
                setOpen((s) => {
                  const n = new Set(s)
                  if (!n.delete(p.id)) n.add(p.id)
                  return n
                })
              }
            />
          ))}
        </ul>
      )}

      {c.candidates.length > 0 && (
        <>
          <div className="mt-3 flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <Input
                type="text"
                value={context}
                onChange={(e) => onContext(e.target.value)}
                aria-label={`${c.name} 맥락`}
                placeholder="이 아이에 대해 덧붙일 맥락 (예: 이번 달 처음으로 친구에게 장난감을 건넴)"
              />
              <p className="mt-1 text-[11px] leading-4 text-muted-foreground">장면 아래에 덧붙여 관찰 일지를 쓸 때 함께 보냅니다.</p>
            </div>
            <Button size="sm" disabled={!canUse} onClick={onWrite}>
              {written ? '이 장면으로 관찰 일지 다시 만들기' : '이 장면으로 관찰 일지 만들기'}
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

function Candidate({
  p,
  on,
  full,
  expanded,
  onToggle,
  onExpand,
}: {
  p: ObsCandidate
  on: boolean
  full: boolean
  expanded: boolean
  onToggle: () => void
  onExpand: () => void
}) {
  const id = `cand-${p.id}`
  return (
    <li
      className={cn(
        'grid min-h-8 grid-cols-[16px_88px_minmax(0,140px)_64px_minmax(0,1fr)] items-start gap-2 py-1 first:pt-0',
        'not-first:border-t not-first:border-border',
        on ? 'text-foreground' : 'text-muted-foreground',
        full && 'opacity-55',
      )}
    >
      <input id={id} type="checkbox" className="mt-[5px] size-3.5 accent-foreground" checked={on} disabled={full} onChange={onToggle} />
      <label htmlFor={id} className="cursor-pointer text-xs leading-6 whitespace-nowrap text-muted-foreground">
        {shortDate(p.date)}
      </label>
      <label
        htmlFor={id}
        title={p.play}
        className={cn(
          'cursor-pointer text-xs text-muted-foreground',
          expanded ? 'py-[3px] leading-[1.7] break-words' : 'truncate leading-6',
        )}
      >
        {p.play}
      </label>
      <span className="flex h-6 items-center">
        <Tag title={p.auto ? '자동으로 고른 장면' : undefined}>{p.type}</Tag>
      </span>
      <button
        type="button"
        onClick={onExpand}
        title="눌러서 펼치기"
        aria-expanded={expanded}
        className={cn(
          'min-w-0 cursor-pointer text-left text-[13px]',
          expanded ? 'py-[3px] leading-[1.7] whitespace-pre-wrap' : 'truncate leading-6',
        )}
      >
        {p.scene}
      </button>
    </li>
  )
}

// ---------- 관찰 일지(한 문서) · 비고(한 칸) ----------

/** 요소 글 → { 본문(관찰내용·해석), 생성 비고, 비고 머리줄이 있었는지 }. 마지막 `비고` 줄부터가 비고다. */
function splitNote(text: string): {
  body: string
  note: string
  hasNote: boolean
} {
  const lines = text.split('\n')
  let at = -1
  lines.forEach((l, i) => {
    if (l.trim() === '비고') at = i
  })
  if (at < 0) return { body: text.trimEnd(), note: '', hasNote: false }
  return {
    body: lines.slice(0, at).join('\n').trimEnd(),
    note: lines
      .slice(at + 1)
      .join('\n')
      .trim(),
    hasNote: true,
  }
}

interface Area {
  label: string
  text: string
}

/** 본문 글 → 관찰내용 줄들 + 해석 영역들. 형식이 깨졌으면 null(평문으로 보인다). */
function parseBody(body: string): { obs: string[]; areas: Area[] } | null {
  const lines = body.split('\n')
  const at = lines.findIndex((l) => l.trim() === '해석 및 지도방안')
  if (lines[0]?.trim() !== '관찰내용' || at < 0) return null
  const obs = lines
    .slice(1, at)
    .map((l) => l.replace(/^\s*-\s*/, '').trim())
    .filter(Boolean)
  const areas = lines
    .slice(at + 1)
    .join('\n')
    .split(/\n\s*\n/)
    .map((b) => b.trim())
    .filter(Boolean)
    .map((b) => {
      const [head, ...rest] = b.split('\n')
      const parts = head.split(' > ').map((x) => x.trim())
      return {
        label: parts.length === 3 ? `${parts[0]} · ${parts[2]}` : parts.join(' · '),
        text: rest.join('\n').trim(),
      }
    })
  return { obs, areas }
}

function Sub({ children }: { children: ReactNode }) {
  return <h3 className="mb-2 text-sm leading-[21px] font-semibold">{children}</h3>
}

function DocBody({ body }: { body: string }) {
  const p = parseBody(body)
  if (!p) return <GenText>{body}</GenText>
  return (
    <>
      <ol className="flex max-w-[44em] flex-col gap-2">
        {p.obs.map((t, i) => (
          <li key={i} className="grid grid-cols-[20px_1fr] gap-1">
            <span className="text-[13px] leading-[25px] text-muted-foreground">{i + 1}.</span>
            <GenText>{t}</GenText>
          </li>
        ))}
      </ol>
      <div className="mt-6 border-t border-dashed border-border pt-5">
        <Sub>해석 및 지도방안</Sub>
        {p.areas.map((a, i) => (
          <div key={i} className={cn('max-w-[44em]', i > 0 && 'mt-4')}>
            <div className="text-xs text-muted-foreground">{a.label}</div>
            <GenText className="mt-0.5">{a.text}</GenText>
          </div>
        ))}
      </div>
    </>
  )
}

function ChildDoc({
  month,
  child: c,
  changed,
  busy,
  registerFlush,
  onRewrite,
  onOpenVersions,
}: {
  month: string
  child: ObsChild
  changed: boolean
  busy: boolean
  registerFlush: (f: () => Promise<void>) => void
  onRewrite: () => void
  onOpenVersions: () => void
}) {
  const save = useElementSave('observation', month)
  const imgs = useObservationImages(month, c.child_id)
  const upImg = useUploadObservationImages(month, c.child_id)
  const delImg = useDeleteObservationImage(month, c.child_id)
  const split = useMemo(() => (c.element ? splitNote(c.element.text) : null), [c.element])

  // 비고 한 칸: 저장된 비고 메모가 있으면 그것(생성 비고도 만든 뒤 이 칸에 들어온다) →
  // 없으면 만든 글의 비고(옛 자료) → 없으면 가정 관찰로 채운 기본 메모
  const fromGenerated = !c.memo.saved && !!split && split.note !== ''
  const cellText = fromGenerated ? split!.note : c.memo.text
  const server = useMemo(
    () => ({
      key: c.memo.key,
      kind: 'obs_memo',
      child_id: c.child_id,
      text: cellText,
      hash: c.memo.hash,
      input: true,
      edited: false,
    }),
    [c.memo.key, cellText, c.memo.hash, c.child_id],
  )
  const note = useAutoField(month, c.memo.key, server, 'observation')
  const flushRef = useRef(note.flush)
  flushRef.current = note.flush
  useEffect(() => {
    registerFlush(() => flushRef.current())
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const fromHome = !c.memo.saved && !fromGenerated && note.value === c.memo.text && c.memo.text !== ''
  const compose = (body: string) =>
    split && (split.hasNote || note.value.trim()) ? `${body.trimEnd()}\n\n비고\n${note.value.trim()}` : body

  return (
    <>
      <Row kind="observation" name="관찰 일지" hint={c.element ? undefined : '아직 없음'} headFirst={!!c.element} noTop>
        <ImageSlots
          images={imgs.data ?? []}
          max={OBS_IMAGE_MAX}
          maxBytes={OBS_IMAGE_MAX_BYTES}
          label={`${c.name} 관찰 일지`}
          uploading={upImg.isPending}
          error={upImg.error?.message ?? delImg.error?.message ?? null}
          onUpload={(files) => upImg.mutateAsync(files)}
          onDelete={(id) => delImg.mutateAsync(id)}
        />
        {c.element && split ? (
          <>
            {changed && (
              <Quiet role="status" className="mb-3">
                장면을 바꿨습니다. 다시 만들어야 반영됩니다.
              </Quiet>
            )}
            <ElementCard
              title="관찰내용"
              kind="observation"
              text={split.body}
              hash={c.element.hash}
              edited={c.element.edited}
              lastVersion={c.element.last_version}
              onOpenVersions={onOpenVersions}
              onSave={(text, baseHash) =>
                save.mutateAsync({
                  key: c.element!.key,
                  text: compose(text),
                  baseHash,
                })
              }
              onRegenerate={onRewrite}
              regenerateDisabled={busy || c.picked_ids.length === 0}
              regenerateLabel="같은 장면으로 다시 만들기"
              renderText={(t) => <DocBody body={t} />}
              copyText={compose(split.body)}
            />
          </>
        ) : (
          <Quiet>
            {c.state === 'ready' && '위에서 장면을 고르고 만들기를 누르면 채워집니다.'}
            {c.state === 'few' && `${c.few_reason ?? '기록이 적음'} · 자동으로 고르지 않았습니다. 장면을 직접 골라 만들 수 있습니다.`}
            {c.state === 'none' && '이 달에 고를 수 있는 놀이·일상 기록이 없어 쓸 수 없습니다.'}
            {c.state === 'written' && '글을 불러오지 못했습니다.'}
          </Quiet>
        )}
      </Row>

      <Row kind="input" name="비고" hint={c.element ? '정리된 문장' : '메모'}>
        <AutoTextarea
          id={`note-${c.child_id}`}
          aria-label={`${c.name} 비고`}
          ref={note.area}
          minRows={2}
          value={note.value}
          onChange={(e) => note.setValue(e.target.value)}
          onBlur={() => void note.flush()}
          placeholder="이 아이에 대해 교사가 남기고 싶은 말을 적어 주세요. 만들고 나면 정리된 비고가 이 칸에 들어갑니다."
        />
        <SaveState below status={note.status} error={note.error} />
        <Conflict field={note} />
        {fromHome && <Quiet className="mt-1">가정 관찰에서 가져옴 · 고치면 그 글로 저장됩니다.</Quiet>}
      </Row>
    </>
  )
}
