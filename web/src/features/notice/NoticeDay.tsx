import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CalendarOff, History, Moon, Users } from 'lucide-react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ChildName } from '@/components/ChildName'
import { ChildTabs, type ChildTab } from '@/components/ChildTabs'
import { ElementCard } from '@/components/ElementCard'
import { HangulExportButton } from '@/components/HangulExportButton'
import { JournalDayText } from '@/components/JournalDayText'
import { JobOverlay } from '@/components/JobOverlay'
import { JobProgress } from '@/components/JobProgress'
import { AutoTextarea } from '@/components/AutoTextarea'
import { NameFixBox } from '@/components/NameFixBox'
import { PlaceholderWarning } from '@/components/PlaceholderWarning'
import { MoreMenu, type MenuItem } from '@/components/MoreMenu'
import { AnchorPopover } from '@/components/Popover'
import { PageFrame } from '@/components/PageFrame'
import { PageHeader } from '@/components/PageHeader'
import { Quiet } from '@/components/Quiet'
import { Row } from '@/components/RowLayout'
import { VersionPanel } from '@/components/VersionPanel'
import { VoiceButton } from '@/components/VoiceButton'
import { Button } from '@/components/ui/button'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useAnchorScroll } from '@/components/useAnchorScroll'
import { useElementSave } from '@/components/useElementSave'
import { useJob } from '@/components/useJob'
import {
  ApiError,
  useAbsencesOn,
  useActiveJobs,
  useChildren,
  useDoc,
  useGenerate,
  useHoliday,
  useNoticeDoc,
  useRetryJob,
  useUnresolvedNames,
  useSetAttendance,
  type AbsenceKind,
  type Child,
  type DayAbsence,
  type DocElement,
  type StepName,
} from '@/lib/api'
import { addDays, isDateStr, isoWeekOf, longDate, shortDate, weekdayShort } from '@/lib/date'
import { cn } from '@/lib/utils'
import { Conflict, SaveState } from '@/components/FieldParts'
import { useAutoField } from './useAutoField'

export function NoticeDay() {
  const date = useParams().date
  if (!isDateStr(date)) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">날짜 주소가 올바르지 않습니다.</p>
        <Link to="/notice" className="mt-2 inline-block text-sm underline">
          오늘 알림장으로
        </Link>
      </div>
    )
  }
  return <Day key={date} date={date} />
}

const ACTIVE = new Set(['queued', 'running'])
const GROUP_KEY = '알림장: 단체'
const KIND_WORD: Record<AbsenceKind, string> = { absent: '결석', home: '가정보육' }
const MEMO_PLACEHOLDER = `오늘 있었던 일을 편하게 적어 주세요. 이런 내용이 있으면 좋습니다.
· 오늘 한 놀이와 활동 (실내놀이·바깥놀이·특별활동, 쓴 놀잇감)
· 아이별로 눈에 띈 모습·한 말·친구와 있었던 일
· 식사·낮잠·건강 등 보호자께 전할 이야기
· 결석·가정보육한 아이와 그 사유`

/** 탭 id: 'common' | 'child:<id>' | 'key:<요소 키>' (명단에 없는 알림장) */
const tabOfElement = (e: DocElement) =>
  e.key === GROUP_KEY ? 'common' : e.child_id !== null ? `child:${e.child_id}` : `key:${e.key}`

function decodeHash(hash: string) {
  try {
    return decodeURIComponent(hash.slice(1))
  } catch {
    return hash.slice(1)
  }
}

function Day({ date }: { date: string }) {
  const navigate = useNavigate()
  const { hash } = useLocation()
  const docQ = useNoticeDoc(date)
  const doc = docQ.data ?? null
  const week = isoWeekOf(date)
  const journalQ = useDoc('journal', week)
  const children = useChildren('all')
  const absQ = useAbsencesOn(date)
  const [versionsOpen, setVersionsOpen] = useState(false)
  const [journalVersionsOpen, setJournalVersionsOpen] = useState(false)

  const els = doc?.elements ?? []
  const memo = useAutoField(date, '메모', els.find((e) => e.key === '메모'))

  const holiday = doc?.holiday ?? ''
  const noticeEls = els.filter((e) => e.kind === 'notice')
  const journalEl = journalQ.data?.elements.find((e) => e.key === `일지: ${date}`)
  const hasResults = noticeEls.length > 0 || !!journalEl
  const childById = useMemo(() => new Map((children.data ?? []).map((c) => [c.id, c])), [children.data])

  // ----- 쉬는 날 -----
  const holidayMut = useHoliday(date)
  const [naming, setNaming] = useState(false)
  const [lifted, setLifted] = useState(false) // 주말 잠금만 화면에서 푼다(저장하지 않음)
  const weekdayName = weekdayShort(date)
  const weekendName = weekdayName === '토' || weekdayName === '일' ? `${weekdayName}요일` : ''
  const hasContent = !!memo.value.trim() || hasResults
  const weekendLocked = !!weekendName && !holiday && !lifted && !hasContent
  const locked = !!holiday || weekendLocked
  const restLabel = holiday
    ? `${holiday} · ${doc?.holiday_source === 'public' ? '공휴일' : '쉬는 날'}`
    : weekendName
      ? `${weekendName} · 주말`
      : ''
  const showRestBlock = !!holiday || weekendLocked || (!!weekendName && lifted && !hasContent)

  // ----- 작성 -----
  const gen = useGenerate(date)
  const retry = useRetryJob()
  const activeJobs = useActiveJobs('notice', date)
  const [jobId, setJobId] = useState<number | null>(null)
  const { job, setJob, reconnect, lost } = useJob(jobId)
  const [genError, setGenError] = useState('')
  const [confirm, setConfirm] = useState<{ edited: string[]; steps?: StepName[]; element?: string } | null>(null)

  useEffect(() => {
    if (jobId === null && activeJobs.data && activeJobs.data.length > 0) setJobId(activeJobs.data[0].id)
  }, [activeJobs.data, jobId])

  const running = !!job && ACTIVE.has(job.status)
  // 이름 정정 박스: 작업이 끝났고 그날 이름이 명단과 안 맞은 장면이 있을 때. 보이는 동안 알림장은 가린다.
  const namesQ = useUnresolvedNames(date)
  const nameFix = !running && !locked && !!namesQ.data && namesQ.data.groups.length > 0 ? namesQ.data : null

  /** element: 알림장 요소 하나만 다시 만든다(steps는 보내지 않는다) */
  async function start(steps?: StepName[], overwrite = false, element?: string) {
    setGenError('')
    await memo.flush()
    try {
      const r = await gen.mutateAsync({ ...(steps ? { steps } : {}), ...(element ? { element } : {}), overwrite })
      setConfirm(null)
      setJob(null)
      setJobId(r.job_id)
      reconnect()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        if (Array.isArray(e.body.edited)) {
          setConfirm({ edited: e.body.edited.map(String), steps, element })
          return
        }
        if (typeof e.body.job_id === 'number') {
          setConfirm(null)
          setJobId(e.body.job_id)
          reconnect()
          return
        }
      }
      setConfirm(null)
      setGenError(e instanceof Error ? e.message : '작성을 시작하지 못했습니다')
    }
  }

  /** 받아쓰기가 끝났을 때: 칸이 비어 있었고 알림장이 아직 하나도 없으면 메모를 저장하고 바로 만든다.
   * 이미 알림장이 있으면(다시 만들기) 메모 저장만 한다. 쉬는 날·잠금이면 저장만 한다. */
  function onVoice(text: string) {
    const wasEmpty = !memo.value.trim()
    memo.insert(text)
    if (wasEmpty && !locked && !running && !gen.isPending && noticeEls.length === 0) void start()
  }

  // ----- 알림장 탭 -----
  const absByChild = useMemo(() => {
    const m = new Map<number, DayAbsence>()
    for (const a of absQ.data ?? []) m.set(a.child_id, a)
    return m
  }, [absQ.data])
  const noticeByTab = useMemo(() => new Map(noticeEls.map((e) => [tabOfElement(e), e])), [noticeEls])

  // 재원 아이 전원 + 명단에 없지만 알림장이 있는 아이·머리글
  const roster = useMemo(() => {
    const list: Child[] = (children.data ?? []).filter((c) => c.status === 'active')
    const ids = new Set(list.map((c) => c.id))
    for (const e of noticeEls) {
      if (e.child_id !== null && !ids.has(e.child_id)) {
        const c = childById.get(e.child_id)
        if (c) {
          list.push(c)
          ids.add(c.id)
        }
      }
    }
    return list
  }, [children.data, noticeEls, childById])
  const extras = noticeEls.filter((e) => e.key !== GROUP_KEY && (e.child_id === null || !childById.has(e.child_id)))

  const anyNotice = noticeEls.length > 0
  const tabs: ChildTab[] = [
    { id: 'common', name: '공통', state: noticeByTab.has('common') ? 'normal' : anyNotice ? 'none' : 'unwritten' },
    ...roster.map((c): ChildTab => {
      const ab = absByChild.get(c.id)
      return {
        id: `child:${c.id}`,
        name: c.name,
        child: c,
        state: ab ? 'absent' : noticeByTab.has(`child:${c.id}`) ? 'normal' : anyNotice ? 'none' : 'unwritten',
        word: ab ? KIND_WORD[ab.kind] : undefined,
        dim: ab ? !noticeByTab.has(`child:${c.id}`) : undefined,   // 결석 아이도 알림장이 있으면 흐리지 않는다
      }
    }),
    ...extras.map((e): ChildTab => ({ id: tabOfElement(e), name: e.key.replace(/^알림장:\s*/, '') })),
  ]
  const present = roster.filter((c) => !absByChild.has(c.id)).length
  const nAbsent = roster.filter((c) => absByChild.get(c.id)?.kind === 'absent').length
  const nHome = roster.filter((c) => absByChild.get(c.id)?.kind === 'home').length

  const [sel, setSel] = useState<string>('common')
  // 출석 팝오버: 알림장이 없는 아이 탭을 누르거나, 이미 고른 아이 탭을 한 번 더 누르거나, ⋯ "출석 바꾸기"를 고르면 그 탭 아래에 뜬다
  const tabRefs = useRef(new Map<string | number, HTMLButtonElement>())
  const [attend, setAttend] = useState<{ childId: number; anchor: HTMLElement } | null>(null)
  const closeAttend = useCallback(() => setAttend(null), [])
  const hasNoticeFor = (c: Child) => noticeByTab.has(`child:${c.id}`)   // 결석·가정보육 아이도 안부 글이 있으면 연다
  function onTab(id: string | number, el: HTMLButtonElement) {
    const t = String(id)
    const child = t.startsWith('child:') ? childById.get(Number(t.slice(6))) : undefined
    // 알림장이 없는 아이는 누르면 바로, 알림장이 있는 아이는 이미 그 탭에 있을 때 한 번 더 누르면 출석 팝오버(다시 누르면 닫힘)
    if (child && (!hasNoticeFor(child) || sel === t)) {
      setAttend((a) => (a?.childId === child.id ? null : { childId: child.id, anchor: el }))
      return
    }
    setAttend(null)
    setSel(t)
  }

  // 주소 해시(#알림장: 이름)가 가리키는 알림장 탭을 먼저 고른다
  const hashKey = hash ? decodeHash(hash) : ''
  const hashTab = hashKey.startsWith('알림장:') ? (els.find((e) => e.key === hashKey) ? tabOfElement(els.find((e) => e.key === hashKey)!) : null) : null
  useEffect(() => {
    if (hashTab) setSel(hashTab)
  }, [hashTab])
  useAnchorScroll(hash, docQ.isSuccess && journalQ.isSuccess && (!hashTab || sel === hashTab))

  const selEl = noticeByTab.get(sel)
  const selChild = sel.startsWith('child:') ? childById.get(Number(sel.slice(6))) : undefined
  const attendChild = attend ? childById.get(attend.childId) : undefined
  // 고른 아이의 알림장이 없어졌으면 공통으로 돌아간다
  useEffect(() => {
    if (selChild && !hasNoticeFor(selChild) && docQ.isSuccess && absQ.isSuccess) setSel('common')
  }) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <PageFrame>
      <div className="relative">
        <PageHeader
          title={
            <Link
              to={`/notice/list?month=${date.slice(0, 7)}`}
              title="이 달 알림장 목록 보기"
              className="underline-offset-4 hover:underline"
            >
              {longDate(date)}
            </Link>
          }
          prevLabel="앞날"
          nextLabel="다음 날"
          onPrev={() => navigate(`/notice/${addDays(date, -1)}`)}
          onNext={() => navigate(`/notice/${addDays(date, 1)}`)}
          tight={showRestBlock}
          right={
            <>
              <Button size="sm" variant="outline" onClick={() => setVersionsOpen(true)}>
                <History className="size-3.5" aria-hidden />
                버전 v{doc?.version ?? 0}
              </Button>
              {noticeEls.some((e) => e.text.trim()) && <HangulExportButton url={`/api/notice/${date}/hangul`} fallbackName={`${date} 알림장.hwpx`} />}
              <DayMenu
                holiday={holiday}
                source={doc?.holiday_source ?? ''}
                onRelease={() => holidayMut.mutate('')}
                onDesignate={() => setNaming(true)}
              />
            </>
          }
        />
        {naming && (
          <HolidayNamePanel
            pending={holidayMut.isPending}
            onCancel={() => setNaming(false)}
            onSave={(name) => holidayMut.mutate(name, { onSuccess: () => setNaming(false) })}
          />
        )}
      </div>

      {docQ.isError && <div className="mb-4"><ErrorText>{docQ.error.message}</ErrorText></div>}
      {journalQ.isError && <div className="mb-4"><ErrorText>{journalQ.error.message}</ErrorText></div>}
      <ErrorText>{holidayMut.error?.message}</ErrorText>

      {showRestBlock && (
        <div className="flex flex-col items-center gap-2 border-t border-border py-8 text-center">
          <CalendarOff className="size-6 text-muted-foreground" aria-hidden />
          <div className="text-[15px]">
            <b className="font-semibold">{restLabel.split(' · ')[0]}</b> · {restLabel.split(' · ')[1]}
          </div>
          <Quiet>작업이 없는 날입니다</Quiet>
          {locked ? (
            <Button
              size="sm"
              variant="outline"
              disabled={holidayMut.isPending}
              onClick={() => (holiday ? holidayMut.mutate('') : setLifted(true))}
            >
              이 날도 작성하기
            </Button>
          ) : (
            <Button size="sm" variant="outline" onClick={() => setLifted(false)}>
              쉬는 날로 되돌리기
            </Button>
          )}
        </div>
      )}

      <div className={cn(locked && 'opacity-45 grayscale')} aria-disabled={locked} inert={locked}>
        {/* 메모 */}
        <Row id="메모" kind="input" name="내용 입력" hint="자동 저장">
          <AutoTextarea
            id="memo-field"
            aria-label="내용 입력"
            ref={memo.area}
            minRows={8}
            value={memo.value}
            onChange={(e) => memo.setValue(e.target.value)}
            onBlur={() => void memo.flush()}
            placeholder={MEMO_PLACEHOLDER}
            disabled={locked}
          />
          <div className="mt-2 flex flex-wrap items-center justify-end gap-3">
            <SaveState status={memo.status} error={memo.error} />
            <VoiceButton onText={onVoice} disabled={locked} />
            <Button size="sm" onClick={() => void start()} disabled={locked || running || gen.isPending || !memo.value.trim()}>
              {hasResults ? '모두 다시 만들기' : '알림장 만들기'}
            </Button>
          </div>
          <Conflict field={memo} />
          <ErrorText>{genError}</ErrorText>
          {job && running && <JobOverlay job={job} title={`${shortDate(date).split(' (')[0]} 알림장 만드는 중`} />}
          {job && !running && (
            <div className="mt-4">
              <JobProgress
                job={job}
                retrying={retry.isPending}
                retryError={retry.error?.message}
                onRetry={() =>
                  retry.mutate(job.id, {
                    onSuccess: (j) => {
                      setJob(j)
                      reconnect()
                    },
                  })
                }
                onDismiss={() => setJobId(null)}
              />
            </div>
          )}
          {lost && !job && <p className="mt-4 text-sm text-destructive">작업 상태를 불러오지 못했습니다.</p>}
          {nameFix && (
            <NameFixBox
              data={nameFix}
              memo={memo.value}
              busy={running || gen.isPending}
              onFix={(text) => {
                memo.setValue(text)
                void start()
              }}
            />
          )}
        </Row>

        {/* 알림장 */}
        <Row
          id="알림장"
          kind="notice"
          name="알림장"
          hint={roster.length > 0 && !nameFix ? `출석 ${present} · 결석 ${nAbsent} · 가정보육 ${nHome}` : undefined}
        >
          {nameFix ? (
            <div aria-disabled inert className="mt-2 rounded-md border border-dashed border-destructive/40 px-4 py-6 text-center text-sm text-destructive">
              이름을 정정하고 다시 만들면 알림장이 보입니다
            </div>
          ) : (
            <>
          <ChildTabs tabs={tabs} value={sel} onChange={onTab} tabRefs={tabRefs} label="알림장" />
          {attend && attendChild && (
            <AnchorPopover anchor={attend.anchor} onClose={closeAttend} label={`${attendChild.name} 출석`}>
              <AttendancePanel
                key={`${attendChild.id}:${absByChild.get(attendChild.id)?.kind}:${absByChild.get(attendChild.id)?.reason}`}
                child={attendChild}
                date={date}
                current={absByChild.get(attendChild.id)}
                onDone={closeAttend}
                onCancel={closeAttend}
              />
            </AnchorPopover>
          )}
          <div className={selEl ? 'mt-5' : 'mt-2'}>
            {selEl ? (
              <NoticeCard
                key={selEl.key}
                date={date}
                el={selEl}
                child={selChild}
                busy={running || gen.isPending}
                onRegenerate={() => void start(undefined, false, selEl.key)}
                onOpenVersions={() => setVersionsOpen(true)}
                menuItems={
                  selChild
                    ? [
                        {
                          label: '출석 바꾸기',
                          onSelect: () => {
                            const el = tabRefs.current.get(`child:${selChild.id}`)
                            if (el) setAttend({ childId: selChild.id, anchor: el })
                          },
                        },
                      ]
                    : []
                }
              />
            ) : sel === 'common' && anyNotice ? (
              <Quiet>공통 알림장이 없습니다 — 다시 만들면 생깁니다</Quiet>
            ) : (
              <Quiet>내용을 입력하고 알림장 만들기를 누르면 여기에 공통 알림장과 아이별 알림장이 나옵니다.</Quiet>
            )}
          </div>
            </>
          )}
        </Row>

        {/* 날짜별 일지 */}
        <Row id="일지" kind="journal" name="날짜별 일지" hint={`보육일지 ${parseInt(week.slice(-2), 10)}주`} headFirst>
          {journalEl ? (
            <JournalCard
              date={date}
              week={week}
              el={journalEl}
              busy={running || gen.isPending}
              onRegenerate={() => void start(['context', 'journal_day'])}
              onOpenVersions={() => setJournalVersionsOpen(true)}
            />
          ) : (
            <Quiet>{anyNotice ? '날짜별 일지가 아직 없습니다. 모두 다시 만들면 생깁니다.' : '알림장을 만들면 여기에 날짜별 일지가 나옵니다.'}</Quiet>
          )}
        </Row>
      </div>

      <VersionPanel type="notice" period={date} open={versionsOpen} onClose={() => setVersionsOpen(false)} />
      <VersionPanel type="journal" period={week} open={journalVersionsOpen} onClose={() => setJournalVersionsOpen(false)} />

      {confirm && (
        <Dialog
          open
          onClose={() => setConfirm(null)}
          title="고친 글이 있습니다"
          description={`고친 글이 있습니다: ${confirm.edited.join(', ')}. 새로 만들면 새 버전이 되고 지금 글은 버전 기록에 남습니다.`}
        >
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirm(null)}>
              취소
            </Button>
            <Button disabled={gen.isPending} onClick={() => void start(confirm.steps, true, confirm.element)}>
              새로 만들기
            </Button>
          </div>
        </Dialog>
      )}
    </PageFrame>
  )
}

/** 머리 ⋯ 메뉴: 쉬는 날 지정·해제. 공휴일(자동)·주말에는 항목이 없어 ⋯를 그리지 않는다. */
function DayMenu({
  holiday,
  source,
  onRelease,
  onDesignate,
}: {
  holiday: string
  source: string
  onRelease: () => void
  onDesignate: () => void
}) {
  const items: MenuItem[] = !holiday
    ? [{ label: '쉬는 날로 지정', onSelect: onDesignate, icon: <Moon className="size-3.5" aria-hidden /> }]
    : source === 'teacher'
      ? [{ label: '쉬는 날 해제', onSelect: onRelease, icon: <CalendarOff className="size-3.5" aria-hidden /> }]
      : []
  if (items.length === 0) return null
  return <MoreMenu items={items} />
}

/** 쉬는 날 이름을 받는 팝오버 모양 패널(머리 오른쪽 아래) */
function HolidayNamePanel({
  pending,
  onCancel,
  onSave,
}: {
  pending: boolean
  onCancel: () => void
  onSave: (name: string) => void
}) {
  const [name, setName] = useState('')
  return (
    <form
      role="dialog"
      aria-label="쉬는 날 이름"
      className="absolute top-full right-0 z-50 -mt-4 w-[280px] rounded-lg border border-border bg-background p-3 shadow-[0_4px_16px_rgba(0,0,0,.08)]"
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
      onSubmit={(e) => {
        e.preventDefault()
        if (name.trim()) onSave(name.trim())
      }}
    >
      <div className="mb-2 text-[13px] font-semibold">쉬는 날 이름</div>
      <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 재량휴업일" aria-label="쉬는 날 이름" autoFocus />
      <div className="mt-2 flex justify-end gap-2">
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          취소
        </Button>
        <Button type="submit" size="sm" disabled={!name.trim() || pending}>
          확인
        </Button>
      </div>
    </form>
  )
}

type Choice = 'present' | AbsenceKind

/** 출석 / 결석 / 가정보육 + 사유. 출석은 그날 기록이 있으면 지운다. */
function AttendancePanel({
  child,
  date,
  current,
  onDone,
  onCancel,
}: {
  child: Child
  date: string
  current: DayAbsence | undefined
  onDone?: () => void
  onCancel?: () => void
}) {
  const set = useSetAttendance(date)
  const [choice, setChoice] = useState<Choice>(current?.kind ?? 'present')
  const [reason, setReason] = useState(current?.reason ?? '')
  const options: [Choice, string][] = [
    ['present', '출석'],
    ['absent', '결석'],
    ['home', '가정보육'],
  ]
  function submit() {
    if (choice === 'present' && !current) {
      onDone?.()
      return
    }
    set.mutate(
      { childId: child.id, kind: choice === 'present' ? null : choice, reason: reason.trim() },
      { onSuccess: () => onDone?.() },
    )
  }
  return (
    <div>
      <div className="mb-2 flex items-center gap-2 text-[13px] font-semibold">
        <ChildName child={child} text={child.name} size={20} />
        <span className="font-normal text-muted-foreground">{current ? KIND_WORD[current.kind] : '출석'}</span>
      </div>
      <div role="group" aria-label="출석 구분" className="mb-2 flex gap-1">
        {options.map(([v, t]) => (
          <button
            key={v}
            type="button"
            aria-pressed={choice === v}
            onClick={() => setChoice(v)}
            className={cn(
              'h-8 flex-1 rounded-md border border-input text-[13px] transition-colors',
              'focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none',
              choice === v ? 'border-foreground bg-foreground text-primary-foreground' : 'hover:bg-accent',
            )}
          >
            {t}
          </button>
        ))}
      </div>
      {choice !== 'present' && (
        <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="사유" aria-label="사유" className="mb-2" />
      )}
      <ErrorText>{set.error?.message}</ErrorText>
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button size="sm" variant="ghost" onClick={onCancel}>
            취소
          </Button>
        )}
        <Button size="sm" disabled={set.isPending} onClick={submit}>
          확인
        </Button>
      </div>
    </div>
  )
}

function NoticeCard({
  date,
  el,
  child,
  busy,
  onRegenerate,
  onOpenVersions,
  menuItems,
}: {
  date: string
  el: DocElement
  child: Child | undefined
  busy: boolean
  onRegenerate: () => void
  onOpenVersions: () => void
  menuItems: MenuItem[]
}) {
  const save = useElementSave('notice', date)
  const label = el.key.replace(/^알림장:\s*/, '')
  const title = child ? (
    <ChildName child={child} text={child.name} size={24} />
  ) : el.key === GROUP_KEY ? (
    <span className="inline-flex items-center gap-2">
      <Users className="size-6 p-1 text-muted-foreground" aria-hidden />
      공통
    </span>
  ) : (
    <span>{label}</span>
  )
  return (
    <ElementCard
      anchorId={el.key}
      title={title}
      kind="notice"
      text={el.text}
      hash={el.hash}
      edited={el.edited}
      lastVersion={el.last_version}
      onOpenVersions={onOpenVersions}
      onSave={(text, baseHash) => save.mutateAsync({ key: el.key, text, baseHash })}
      onRegenerate={onRegenerate}
      regenerateDisabled={busy}
      regenerateLabel="이 알림장 다시 만들기"
      menuItems={menuItems}
    />
  )
}

function JournalCard({
  date,
  week,
  el,
  busy,
  onRegenerate,
  onOpenVersions,
}: {
  date: string
  week: string
  el: DocElement
  busy: boolean
  onRegenerate: () => void
  onOpenVersions: () => void
}) {
  const save = useElementSave('journal', week)
  const [, m, d] = date.split('-').map(Number)
  return (
    <>
      <ElementCard
        anchorId="일지"
        title={
          <>
            {m}월 {d}일
            <span className="ml-2 text-xs font-normal text-muted-foreground">보육일지 {parseInt(week.slice(-2), 10)}주에 들어갑니다</span>
          </>
        }
        kind="journal"
        text={el.text}
        hash={el.hash}
        edited={el.edited}
        lastVersion={el.last_version}
        onOpenVersions={onOpenVersions}
        onSave={(text, baseHash) => save.mutateAsync({ key: el.key, text, baseHash })}
        renderText={(t) => <JournalDayText text={t} elKey={el.key} hash={el.hash} week={week} />}
        onRegenerate={onRegenerate}
        regenerateDisabled={busy}
        regenerateLabel="일지 다시 만들기"
      />
      <PlaceholderWarning text={el.text} />
    </>
  )
}
