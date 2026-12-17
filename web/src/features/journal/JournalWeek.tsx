import { useMemo, useState, type ReactNode } from 'react'
import { FileText, History, Pencil } from 'lucide-react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { AutoTextarea } from '@/components/AutoTextarea'
import { Conflict, SaveState } from '@/components/FieldParts'
import { ElementCard } from '@/components/ElementCard'
import { GenText } from '@/components/GenText'
import { JournalDayText } from '@/components/JournalDayText'
import { PlaceholderWarning } from '@/components/PlaceholderWarning'
import { ItemHeader } from '@/components/ItemHeader'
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
import { Input } from '@/components/ui/input'
import { Dialog, ErrorText } from '@/components/ui/dialog'
import { jumpTo, useAnchorScroll } from '@/components/useAnchorScroll'
import { useElementSave } from '@/components/useElementSave'
import { useGenFlow } from '@/components/useGenFlow'
import { useAutoField } from '@/features/notice/useAutoField'
import {
  useGenerate,
  useNoticeDoc,
  useWeek,
  useWeekGenerate,
  weekInputValue,
  setWeekInputValue,
  type DocElement,
  type WeekDay,
  type WeekState,
} from '@/lib/api'
import { addWeeks, dayLabel, isoWeekOf, isWeekStr, shortDate, weekDates, weekdayShort } from '@/lib/date'
import { cn } from '@/lib/utils'

const EXPECTATION = '교사의 기대'
const PLAY = '놀이 및 특별활동'
const TOYS = '놀잇감'
const NEXT_PLAN = '다음 주 예상 놀이 및 지원계획'
const NOTE = '비고'
const WEEK_INPUT = '주간 입력'
const DAY_NOTE = '반 운영 특이사항'

const split = (s: string) =>
  s
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean)

export function JournalWeek() {
  const week = useParams().week
  if (!isWeekStr(week)) {
    return (
      <div className="mx-auto max-w-[1152px] px-10 py-10">
        <p className="text-sm">주 주소가 올바르지 않습니다.</p>
        <Link to="/journal" className="mt-2 inline-block text-sm underline">
          이번 주 보육 일지로
        </Link>
      </div>
    )
  }
  return <Week key={week} week={week} />
}

const isWeekend = (date: string) => ['토', '일'].includes(weekdayShort(date))

function Week({ week }: { week: string }) {
  const navigate = useNavigate()
  const { hash } = useLocation()
  const q = useWeek(week)
  const data = q.data
  const [versionsOpen, setVersionsOpen] = useState(false)

  useAnchorScroll(hash, !!data)

  const go = (w: string) => navigate(`/journal/${w}`)

  return (
    <PageFrame>
      <PageHeader
        title={
          <Link to="/journal/list" title="보육 일지 전체 목록 보기" className="underline-offset-4 hover:underline">
            {data?.label ?? week}
          </Link>
        }
        prevLabel="앞주"
        nextLabel="다음 주"
        onPrev={() => go(addWeeks(week, -1))}
        onNext={() => go(addWeeks(week, 1))}
        right={
          <>
            {data?.doc && (
              <Button size="sm" variant="outline" onClick={() => setVersionsOpen(true)}>
                <History className="size-3.5" aria-hidden />
                버전 v{data.doc.version}
              </Button>
            )}
            {data && (
              <HangulExportButton url={`/api/journal/${encodeURIComponent(week)}/hangul`} fallbackName={`보육일지_${week}.hwpx`} />
            )}
          </>
        }
      />

      {q.isPending && <Quiet>불러오는 중…</Quiet>}
      {q.isError && (
        <div className="rounded-md bg-muted px-4 py-3 text-sm">
          <p>주간 화면을 불러오지 못했습니다.</p>
          <p className="mt-1 text-xs text-muted-foreground">{q.error.message}</p>
          <Button size="sm" variant="outline" className="mt-2" onClick={() => void q.refetch()}>
            다시 불러오기
          </Button>
        </div>
      )}

      {data && <Body week={week} data={data} onOpenVersions={() => setVersionsOpen(true)} />}

      {data?.doc && (
        <VersionPanel type="journal" period={week} open={versionsOpen} onClose={() => setVersionsOpen(false)} />
      )}
    </PageFrame>
  )
}

function Body({ week, data, onOpenVersions }: { week: string; data: WeekState; onOpenVersions: () => void }) {
  const navigate = useNavigate()
  const byDate = useMemo(() => new Map(data.days.map((d) => [d.date, d])), [data.days])
  // 응답에 일곱 날이 다 없으면 주 날짜로 채워서 띠를 그린다
  const days: WeekDay[] = weekDates(week).map(
    (date) =>
      byDate.get(date) ?? {
        date,
        weekday: weekdayShort(date),
        state: 'empty',
        holiday: '',
        journal: null,
        notes: '',
        absence_lines: [],
        version: 0,
        changed_since_week: false,
      },
  )
  const els = data.doc?.elements ?? []
  const find = (key: string) => els.find((e) => e.key === key)
  const known = new Set([EXPECTATION, PLAY, TOYS, NEXT_PLAN])
  const extraEls = els.filter((e) => e.kind === 'week_part' && !known.has(e.key))
  const hasResult = els.some((e) => e.kind === 'week_part' && e.key !== EXPECTATION)

  // 교사의 기대(한 칸) · 주간 입력(놀잇감·다음 주 주제 값을 담는 저장 칸)
  const exp = useAutoField(week, EXPECTATION, find(EXPECTATION), 'journal')
  const input = useAutoField(week, WEEK_INPUT, find(WEEK_INPUT), 'journal')
  const gen = useWeekGenerate(week)
  const flow = useGenFlow(
    'journal',
    week,
    (overwrite) => gen.mutateAsync({ overwrite }),
    async () => {
      await exp.flush()
      await input.flush()
    },
  )
  const disabled = !data.can_generate || flow.busy
  const stale = hasResult && data.stale_days.length > 0

  function pick(d: WeekDay) {
    if (!jumpTo(d.date)) navigate(`/notice/${d.date}`)
  }

  const nJournal = days.filter((d) => d.state === 'journal').length
  const nNone = days.filter((d, i) => i < 5 && d.state !== 'journal' && d.state !== 'holiday').length
  const shown = days.filter((d, i) => i < 5 || d.state === 'journal' || (d.state === 'notice' && !!d.notice_text))

  return (
    <>
      {/* 교사의 기대 */}
      <Row id={EXPECTATION} kind="input" name="교사의 기대" hint="자동 저장">
        <AutoTextarea
          id="week-expectation"
          aria-label="이번 주 교사의 기대"
          ref={exp.area}
          minRows={2}
          value={exp.value}
          onChange={(e) => exp.setValue(e.target.value)}
          onBlur={() => void exp.flush()}
          placeholder="이번 주 교사의 기대를 적어 주세요. 비워 두면 일지를 보고 한 문장으로 채웁니다."
        />
        <Conflict field={exp} />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
            {!data.can_generate && data.reason && <Quiet>{data.reason}</Quiet>}
            {stale && (
              <Quiet role="status" className="inline-flex items-center gap-2">
                <Tag>바뀜</Tag>
                날짜별 일지가 바뀌었습니다 ({data.stale_days.map((d) => dayLabel(d)).join(', ')})
              </Quiet>
            )}
          </div>
          <div className="ml-auto flex items-center gap-3">
            <SaveState status={exp.status} error={exp.error} />
            <Button size="sm" disabled={disabled} onClick={() => void flow.start()}>
              {hasResult ? '주간 일지 다시 만들기' : '주간 일지 만들기'}
            </Button>
          </div>
        </div>
        {data.warnings.length > 0 && (
          <ul className="mt-2 grid gap-0.5" aria-label="알림">
            {data.warnings.map((w) => (
              <li key={w}>
                <Quiet>· {w}</Quiet>
              </li>
            ))}
          </ul>
        )}
        <ErrorText>{flow.error}</ErrorText>
        {flow.progress && flow.running && (
          <JobOverlay job={flow.progress.job} title={`보육 일지 ${week.match(/W0*(\d+)/)?.[1] ?? week}주 만드는 중`} />
        )}
        {flow.progress && !flow.running && (
          <div className="mt-4">
            <JobProgress {...flow.progress} />
          </div>
        )}
        {flow.lost && <p className="mt-4 text-sm text-destructive">작업 상태를 불러오지 못했습니다.</p>}
        {flow.confirm && (
          <Dialog
            open
            onClose={flow.closeConfirm}
            title="고친 글이 있습니다"
            description={`고친 주간 글이 있습니다: ${flow.confirm.join(', ')}. 새로 만들면 새 버전이 되고 지금 글은 버전 기록에 남습니다.`}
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
      </Row>

      {/* 놀이 및 놀잇감 */}
      <Row kind="journal" name="놀이 및 놀잇감" hint="일지에서 수집">
        <PlayAndToys week={week} play={find(PLAY)} toysEl={find(TOYS)} input={input} />
      </Row>

      {/* 날짜별 일지 */}
      <Row
        id="날짜별 일지"
        kind="journal"
        name="날짜별 일지"
        hint={`${nJournal}일 작성${nNone > 0 ? ` · ${nNone}일 없음` : ''}`}
      >
        <Strip days={days} onPick={pick} />
        <div className="mt-5">
          {shown.map((d, i) => (
            <DayEntry key={d.date} day={d} first={i === 0} onOpenVersions={onOpenVersions} />
          ))}
        </div>
      </Row>

      {/* 다음 주 예상 놀이 및 지원계획 */}
      <Row id={NEXT_PLAN} kind="journal" name="다음 주" hint="일지를 바탕으로 씁니다" headFirst>
        {find(NEXT_PLAN) ? (
          <WeeklyCard week={week} el={find(NEXT_PLAN)!} onOpenVersions={onOpenVersions} />
        ) : (
          <>
            <ItemHeader title={NEXT_PLAN} />
            <Quiet>주간 일지를 만들면 채워집니다</Quiet>
          </>
        )}
        {extraEls.map((e) => (
          <div key={e.key} className="mt-6">
            <WeeklyCard week={week} el={e} onOpenVersions={onOpenVersions} />
          </div>
        ))}
      </Row>

      {/* 비고 */}
      <NoteRow week={week} data={data} />
    </>
  )
}

// ---------- 놀이 및 놀잇감 ----------

function Line({
  label,
  tip,
  first,
  editing,
  onEdit,
  view,
  editor,
  actions,
  error,
}: {
  label: string
  tip?: string
  first?: boolean
  editing: boolean
  onEdit?: () => void
  view: ReactNode
  editor: ReactNode
  /** 편집 중 오른쪽 저장·취소 */
  actions: ReactNode
  error?: ReactNode
}) {
  return (
    <div
      title={tip}
      className={cn('grid min-h-8 grid-cols-[64px_minmax(0,1fr)_auto] items-start gap-3 py-[5.5px]', first ? 'pt-0' : 'border-t border-border')}
    >
      <span className={cn('text-xs leading-[21px] text-muted-foreground', editing && 'pt-[5.5px]')}>{label}</span>
      <div className="min-w-0 text-[13px] leading-[21px]">
        {editing ? editor : view}
        {error}
      </div>
      <div className={cn('flex items-center gap-2', first && !editing && '-mt-[5.5px]')}>
        {editing
          ? actions
          : onEdit && (
              <Button variant="ghost" size="icon" onClick={onEdit} aria-label={`${label} 고치기`} title={`${label} 고치기`}>
                <Pencil className="size-4" aria-hidden />
              </Button>
            )}
      </div>
    </div>
  )
}

function PlayAndToys({
  week,
  play,
  toysEl,
  input,
}: {
  week: string
  play: DocElement | undefined
  toysEl: DocElement | undefined
  input: ReturnType<typeof useAutoField>
}) {
  const save = useElementSave('journal', week)
  const [edit, setEdit] = useState<'play' | 'toys' | null>(null)
  const [draft, setDraft] = useState('')
  const [adding, setAdding] = useState(false)
  const [addValue, setAddValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // 놀잇감: 만든 놀잇감 칸 + 주간 입력에 적은 놀잇감 중 아직 안 들어간 것
  const elToys = split(toysEl?.text ?? '')
  const inputToys = split(weekInputValue(input.value, '놀잇감'))
  const toys = [...elToys, ...inputToys.filter((t) => !elToys.includes(t))]

  const tip = (el?: DocElement) =>
    el?.last_version ? `v${el.last_version.n}${el.edited ? ' · 고침' : ''}` : undefined

  function open(which: 'play' | 'toys') {
    setError('')
    setAdding(false)
    setDraft(which === 'play' ? (play?.text ?? '') : toys.join(', '))
    setEdit(which)
  }
  function cancel() {
    setEdit(null)
    setError('')
  }

  /** 놀잇감 목록 저장: 주간 입력의 놀잇감 값(저장 형식 그대로)과, 만든 놀잇감 칸이 있으면 그 칸도 맞춘다 */
  async function saveToys(list: string[]) {
    const joined = list.join(', ')
    setError('')
    setBusy(true)
    try {
      input.setValue(setWeekInputValue(input.value, '놀잇감', joined))
      await input.flush()
      if (toysEl && toysEl.text.trim() !== joined) {
        await save.mutateAsync({ key: TOYS, text: joined, baseHash: toysEl.hash })
      }
      setEdit(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장하지 못했습니다')
    } finally {
      setBusy(false)
    }
  }
  async function savePlay() {
    if (!play) return
    setError('')
    setBusy(true)
    try {
      await save.mutateAsync({ key: PLAY, text: draft, baseHash: play.hash })
      setEdit(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장하지 못했습니다')
    } finally {
      setBusy(false)
    }
  }
  function commitAdd() {
    const v = addValue.trim()
    setAdding(false)
    setAddValue('')
    if (v && !toys.includes(v)) void saveToys([...toys, v])
  }

  const empty = <Quiet className="inline">주간 일지를 만들면 채워집니다</Quiet>
  const emptyToys = <Quiet className="inline text-muted-foreground/60">놀잇감 없음. 주간 일지를 만들면 채워집니다</Quiet>
  const errorLine = error ? <p role="alert" className="mt-1 text-xs text-destructive">{error}</p> : null
  const buttons = (onSave: () => void) => (
    <>
      <Button size="sm" disabled={busy} onClick={onSave}>
        저장
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={cancel}>
        취소
      </Button>
    </>
  )

  return (
    <div className="flex flex-col">
      <Line
        first
        label="특별활동"
        tip={tip(play)}
        editing={edit === 'play'}
        onEdit={play ? () => open('play') : undefined}
        view={play?.text.trim() ? <span className="whitespace-pre-wrap">{play.text}</span> : empty}
        editor={<AutoTextarea gen aria-label="특별활동 고치기" minRows={2} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />}
        actions={buttons(() => void savePlay())}
        error={edit === 'play' ? errorLine : null}
      />
      <Line
        label="놀잇감"
        tip={tip(toysEl)}
        editing={edit === 'toys'}
        onEdit={() => open('toys')}
        view={
          <>
            {toys.length > 0 ? toys.join(', ') : emptyToys}
            {adding ? (
              <Input
                autoFocus
                aria-label="놀잇감 이름"
                placeholder="놀잇감 이름"
                value={addValue}
                onChange={(e) => setAddValue(e.target.value)}
                onBlur={commitAdd}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return
                  if (e.key === 'Escape') {
                    setAddValue('')
                    setAdding(false)
                  } else if (e.key === 'Enter') {
                    e.preventDefault()
                    commitAdd()
                  }
                }}
                className="mx-1.5 -my-[5.5px] inline-block w-[140px] align-middle"
              />
            ) : (
              <button
                type="button"
                onClick={() => {
                  setError('')
                  setAdding(true)
                }}
                disabled={busy}
                className="ml-1.5 h-[22px] rounded-md px-1.5 text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                + 추가
              </button>
            )}
            {edit !== 'toys' && errorLine}
          </>
        }
        editor={<Input aria-label="놀잇감 고치기" placeholder="쉼표(,)로 나눠 적어 주세요 — 예: 블록, 소꿉놀이 세트, 그림책" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />}
        actions={buttons(() => void saveToys(split(draft)))}
        error={edit === 'toys' ? errorLine : null}
      />
      <div className="relative h-0">
        <div className="absolute top-1 right-0">
          <SaveState status={input.status} error={input.error} />
        </div>
      </div>
      <Conflict field={input} />
    </div>
  )
}

// ---------- 날짜별 일지 ----------

function stateText(d: WeekDay) {
  switch (d.state) {
    case 'journal':
      return '일지'
    case 'notice':
      return '알림장만'
    case 'memo':
      return '메모만'
    case 'holiday':
      return d.holiday || '쉬는 날'
    default:
      return '비어 있음'
  }
}

function Strip({ days, onPick }: { days: WeekDay[]; onPick: (d: WeekDay) => void }) {
  return (
    <ol aria-label="요일 칩" className="flex gap-1">
      {days.map((d, i) => (
        <li key={d.date} className="flex min-w-0 flex-1">
          <button
            type="button"
            onClick={() => onPick(d)}
            className={cn(
              'flex w-full min-w-0 flex-col items-center gap-0.5 rounded-md border border-border bg-background px-0.5 py-1.5 text-[13px] leading-[1.3] transition-colors',
              'hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none',
              d.state !== 'journal' && 'bg-muted text-muted-foreground',
              i >= 5 && d.state !== 'journal' && d.state !== 'notice' && 'opacity-55',
            )}
          >
            <span>
              {d.weekday} {dayLabel(d.date).split(' ')[0].split('/')[1]}
            </span>
            <span className="text-[11px] whitespace-nowrap text-muted-foreground">{stateText(d)}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

function DayBlock({ id, first, children }: { id: string; first: boolean; children: ReactNode }) {
  return (
    <div
      id={id}
      className={cn(
        'relative -mx-3 scroll-mt-6 rounded-lg px-3 py-5',
        first ? 'pt-0' : 'before:absolute before:inset-x-3 before:top-0 before:border-t before:border-border before:content-[""]',
      )}
    >
      {children}
    </div>
  )
}

function DayEntry({ day, first, onOpenVersions }: { day: WeekDay; first: boolean; onOpenVersions: () => void }) {
  const label = dayLabel(day.date)
  if (day.journal) return <DayJournalCard day={day} first={first} onOpenVersions={onOpenVersions} />

  if (day.state === 'holiday') {
    return (
      <DayBlock id={day.date} first={first}>
        <ItemHeader title={label} />
        <Quiet>쉬는 날{day.holiday && ` · ${day.holiday}`}</Quiet>
      </DayBlock>
    )
  }

  if (isWeekend(day.date)) {
    return (
      <DayBlock id={day.date} first={first}>
        <ItemHeader
          title={
            <>
              {label} <span className="font-normal text-muted-foreground">알림장</span>
            </>
          }
          extra={
            <Link to={`/notice/${day.date}`} className="px-2 text-[13px] text-muted-foreground underline">
              알림장에서 고치기
            </Link>
          }
        />
        <GenText>{day.notice_text}</GenText>
        <Quiet afterHead>주간 일지에 이 알림장이 함께 들어갑니다.</Quiet>
      </DayBlock>
    )
  }

  // 평일인데 일지가 없다
  return (
    <DayBlock id={day.date} first={first}>
      <ItemHeader title={label} />
      <Quiet>
        {day.state === 'notice' ? '일지가 없습니다' : '기록이 없습니다'} ·{' '}
        <Link to={`/notice/${day.date}`} className="underline">
          알림장 화면으로
        </Link>
      </Quiet>
    </DayBlock>
  )
}

function DayJournalCard({ day, first, onOpenVersions }: { day: WeekDay; first: boolean; onOpenVersions: () => void }) {
  const navigate = useNavigate()
  const j = day.journal!
  const save = useElementSave('journal', isoWeekOf(day.date))
  const gen = useGenerate(day.date)
  const flow = useGenFlow('notice', day.date, (overwrite) =>
    gen.mutateAsync({ steps: ['context', 'journal_day'], overwrite }),
  )
  return (
    <DayBlock id={day.date} first={first}>
      <ElementCard
        title={
          <span className="inline-flex items-center gap-2">
            {dayLabel(day.date)}
            {day.changed_since_week && <Tag title="주간 일지를 만든 뒤에 바뀜">바뀜</Tag>}
          </span>
        }
        kind="journal"
        text={j.text}
        hash={j.hash}
        edited={j.edited}
        lastVersion={j.last_version}
        onOpenVersions={onOpenVersions}
        onSave={(text, baseHash) => save.mutateAsync({ key: j.key, text, baseHash })}
        renderText={(t) => <JournalDayText text={t} elKey={j.key} hash={j.hash} week={isoWeekOf(day.date)} />}
        onRegenerate={() => void flow.start()}
        regenerateDisabled={flow.busy}
        regenerateLabel="일지 다시 만들기"
        menuItems={[
          {
            label: '알림장 보기',
            onSelect: () => navigate(`/notice/${day.date}`),
            icon: <FileText className="size-3.5" aria-hidden />,
          },
        ]}
      />
      <PlaceholderWarning text={j.text} />
      <DayNote date={day.date} absenceLines={day.absence_lines} />
      {flow.progress && flow.running && (
        <JobOverlay job={flow.progress.job} title={`${shortDate(day.date).split(' (')[0]} 일지 만드는 중`} />
      )}
      {flow.progress && !flow.running && (
        <div className="mt-3">
          <JobProgress {...flow.progress} />
        </div>
      )}
      {flow.lost && <p className="mt-3 text-sm text-destructive">작업 상태를 불러오지 못했습니다.</p>}
      <ErrorText>{flow.error}</ErrorText>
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
    </DayBlock>
  )
}

/**
 * 그날의 반 운영 특이사항. 결석 줄은 전체 이름으로 따로 보여 주고 교사가 쓴 줄만 고친다.
 * 그날 알림장 문서가 없으면 첫 저장이 문서를 만든다(알림장 화면이 예전에 쓰던 방식과 같다).
 */
function DayNote({ date, absenceLines }: { date: string; absenceLines: string[] }) {
  const q = useNoticeDoc(date)
  return <DayNoteField key={q.isPending ? 'loading' : 'ready'} date={date} absenceLines={absenceLines} server={q.data?.elements.find((e) => e.key === DAY_NOTE)} loading={q.isPending} />
}

// 서버의 merge_notes와 같은 규칙. 저장된 결석 줄은 입력·충돌 안내에 넣지 않는다.
const teacherNote = (text: string) => text
  .split(/\r?\n/)
  .filter((line) => !/^\s*(결석:|가정보육:)/.test(line))
  .join('\n')
  .replace(/^\n+|\n+$/g, '')

function DayNoteField({ date, absenceLines, server, loading }: { date: string; absenceLines: string[]; server: DocElement | undefined; loading: boolean }) {
  const f = useAutoField(date, DAY_NOTE, server, 'notice', teacherNote)
  const id = `note-${date}`
  return (
    <div className="mt-3 grid grid-cols-[92px_minmax(0,1fr)] items-center gap-x-3">
      {absenceLines.length > 0 && (
        <>
          <span className="text-xs whitespace-nowrap text-muted-foreground">출결</span>
          <p className="min-w-0 py-1 text-[13px] leading-[21px] whitespace-pre-wrap">{absenceLines.join('\n')}</p>
        </>
      )}
      <label htmlFor={id} className="text-xs whitespace-nowrap text-muted-foreground">
        반 운영 특이사항
      </label>
      <div className="min-w-0">
        <AutoTextarea
          id={id}
          minRows={1}
          className="rounded-none border-0 border-b border-input bg-transparent px-0 focus-visible:border-ring focus-visible:ring-0"
          value={f.value}
          disabled={loading}
          placeholder="없음"
          onChange={(e) => f.setValue(e.target.value)}
          onBlur={() => void f.flush()}
        />
      </div>
      <div className="col-start-2">
        <SaveState below status={f.status} error={f.error} />
        <Conflict field={f} />
      </div>
    </div>
  )
}

// ---------- 다음 주 · 비고 ----------

function WeeklyCard({ week, el, onOpenVersions }: { week: string; el: DocElement; onOpenVersions: () => void }) {
  const save = useElementSave('journal', week)
  return (
    <ElementCard
      title={<span>{el.key}</span>}
      kind="journal"
      text={el.text}
      hash={el.hash}
      edited={el.edited}
      lastVersion={el.last_version}
      onOpenVersions={onOpenVersions}
      onSave={(text, baseHash) => save.mutateAsync({ key: el.key, text, baseHash })}
    />
  )
}

/** 교사가 직접 쓰는 비고 칸. 자동 저장 */
function NoteRow({ week, data }: { week: string; data: WeekState }) {
  // 저장된 비고가 비어 있으면 기본 글이 실제 값으로 들어간다(내보내기도 같은 규칙). 고치기 전에는 파일에 쓰지 않는다.
  const saved = data.doc?.elements.find((e) => e.key === NOTE)
  const server: DocElement =
    saved && saved.text.trim()
      ? saved
      : { key: NOTE, kind: 'input', child_id: null, hash: saved?.hash ?? '', input: true, edited: false, text: data.default_note }
  const field = useAutoField(week, NOTE, server, 'journal')
  return (
    <Row id={NOTE} kind="input" name="비고" hint="표 맨 아래 칸">
      <AutoTextarea
        id="week-note"
        aria-label="비고"
        ref={field.area}
        minRows={2}
        value={field.value}
        onChange={(e) => field.setValue(e.target.value)}
        onBlur={() => void field.flush()}
        placeholder="기본 문장이 들어가 있습니다. 비우면 내보낼 때 기본 문장을 씁니다."
      />
      <div className="relative h-0">
        <div className="absolute top-1 right-0">
          <SaveState status={field.status} error={field.error} />
        </div>
      </div>
      <Conflict field={field} />
    </Row>
  )
}
