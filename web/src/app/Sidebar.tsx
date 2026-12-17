import { Fragment, useRef, useState } from 'react'
import { useSidebarWidth } from '@/app/useSidebarWidth'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { NavLink, useLocation } from 'react-router-dom'
import { bottomTabs, findActiveTab, mainTabs, type NavTab } from '@/app/nav'
import { ScrollReset } from '@/app/ScrollReset'
import { ChildName } from '@/components/ChildName'
import { api, useChatSessions, useChildren, useHolidays, type DocListItem, type DocType } from '@/lib/api'
import { todayStr } from '@/features/children/util'
import { addDays, addMonths, addWeeks, isDateStr, isoWeekOf, isWeekStr, shortDate, weekDates, weekLabel } from '@/lib/date'
import { cn } from '@/lib/utils'

function TabLink({ tab, active }: { tab: NavTab; active: boolean }) {
  const Icon = tab.icon
  return (
    <NavLink
      to={tab.to}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors',
        active
          ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
          : 'text-sidebar-foreground hover:bg-sidebar-accent/60',
      )}
    >
      <Icon className="size-4 shrink-0" aria-hidden />
      {tab.label}
    </NavLink>
  )
}

/** 아이 관리 탭: 현재 반의 아이를 작은 사진 + 전체 이름으로 나열 */
function SidebarChildren() {
  const { data } = useChildren('current')
  if (!data || data.length === 0) return null
  return (
    <div className="mt-5">
      <div className="mb-1.5 text-xs text-muted-foreground/70">현재 반 아이</div>
      <ul className="flex flex-col gap-0.5">
        {data.map((c) => (
          <li key={c.id}>
            <NavLink
              to={`/children/${c.id}`}
              className={({ isActive }) =>
                cn(
                  'flex items-center rounded-md px-2 py-1 text-[13px] text-muted-foreground transition-colors hover:text-foreground',
                  isActive && 'font-medium text-foreground',
                  c.status === 'inactive' && 'opacity-60',
                )
              }
            >
              <ChildName child={c} text={c.name} size={18} />
            </NavLink>
          </li>
        ))}
      </ul>
    </div>
  )
}

type SidebarDoc = DocListItem & { notice_count: number; part_count: number; observation_count: number }

/** 표시하는 날짜 범위만 받는다. 기존 문서 저장의 목록 갱신도 함께 적용된다. */
function useSidebarDocs(type: DocType, from: string, to: string) {
  return useQuery({
    queryKey: ['docs', 'sidebar', type, from, to],
    queryFn: async () => (await api.get<{ documents: SidebarDoc[] }>(
      `/api/docs?${new URLSearchParams({ type, from, to })}`,
    )).documents,
    retry: false,
  })
}

/** 날짜 항목은 항상 보이고, 작성된 문서는 오른쪽 점으로 구분한다. */
function PeriodLink({ type, period, label, doc, current, holiday }: {
  type: DocType; period: string; label: string; doc?: SidebarDoc; current: boolean; holiday?: string
}) {
  const written = !!doc && (type === 'notice' ? doc.notice_count : type === 'journal' ? doc.part_count : doc.observation_count) > 0
  return (
    <li>
      <NavLink
        to={`/${type}/${period}`}
        end
        aria-current={current ? 'page' : undefined}
        title={holiday ? `쉬는 날: ${holiday}` : undefined}
        className={cn(
          'flex items-center justify-between gap-2 rounded-md px-2 py-1 text-[13px] text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          current && 'font-medium text-foreground',
          type === 'notice' && (holiday || doc?.holiday) && 'opacity-50',
        )}
      >
        <span>{label}</span>
        <span className="flex w-2 shrink-0 justify-center">
          {written && <><span className="size-1.5 rounded-full bg-current" aria-hidden /><span className="sr-only">작성됨</span></>}
        </span>
      </NavLink>
    </li>
  )
}

/** 알림장: 보고 있는 날짜가 속한 월~일. */
function NoticeDateItems() {
  const { pathname } = useLocation()
  const param = /^\/notice\/([^/]+)\/?$/.exec(pathname)?.[1]
  const selected = isDateStr(param) ? param : todayStr()
  const dates = weekDates(isoWeekOf(selected))
  const { data } = useSidebarDocs('notice', dates[0], dates[6])
  const holidays = useHolidays(dates[0], dates[6])
  const week = isoWeekOf(selected)
  const showNext = week !== isoWeekOf(todayStr())
  return <>
    <WeekJump to={`/notice/${addDays(selected, -7)}`} label="지난 주" icon={ChevronUp} />
    {dates.map((day) => (
      <PeriodLink key={day} type="notice" period={day} label={shortDate(day)}
        doc={data?.find((d) => d.period === day)} current={param === day}
        holiday={holidays.data?.find((d) => d.date === day)?.name} />
    ))}
    {showNext && <WeekJump to={`/notice/${addDays(selected, 7)}`} label="다음 주" icon={ChevronDown} />}
  </>
}

/** 보던 날짜와 같은 요일의 지난주·다음주로 가는 항목. 날짜 항목과 구별되게 흐린 색 + 화살표. */
function WeekJump({ to, label, icon: Icon }: { to: string; label: string; icon: typeof ChevronUp }) {
  return (
    <li>
      <NavLink to={to} end
        className="flex items-center gap-1 rounded-md px-2 py-1 text-[13px] text-muted-foreground/60 transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Icon className="size-3.5 shrink-0" aria-hidden />{label}
      </NavLink>
    </li>
  )
}

/** 동적 항목 한 줄 */
function SubLink({ to, dim, children }: { to: string; dim?: boolean; children: React.ReactNode }) {
  return (
    <li>
      <NavLink
        to={to}
        end
        className={({ isActive }) =>
          cn(
            'block rounded-md px-2 py-1 text-[13px] text-muted-foreground transition-colors hover:text-foreground',
            isActive && 'font-medium text-foreground',
            dim && 'opacity-50',
          )
        }
      >
        {children}
      </NavLink>
    </li>
  )
}

/** 메인 탭: 최근 대화 10개(제목) */
function ChatRecentItems() {
  const { data } = useChatSessions(10)
  return (
    <>
      {(data ?? []).slice(0, 10).map((c) => (
        <SubLink key={c.id} to={`/chat/${c.id}`}>
          <span className="block truncate">{c.title || '제목 없음'}</span>
        </SubLink>
      ))}
    </>
  )
}

/** 보육 일지: 보고 있는 주 앞뒤 2주씩, 오래된 주부터. */
function JournalWeekItems() {
  const { pathname } = useLocation()
  const param = /^\/journal\/([^/]+)\/?$/.exec(pathname)?.[1]
  const selected = isWeekStr(param) ? param : isoWeekOf(todayStr())
  const weeks = [-2, -1, 0, 1, 2].map((n) => addWeeks(selected, n))
  const { data } = useSidebarDocs('journal', weekDates(weeks[0])[0], weekDates(weeks[4])[6])
  return <>{weeks.map((week) => {
    const doc = data?.find((d) => d.period === week)
    return <PeriodLink key={week} type="journal" period={week} label={doc?.label || weekLabel(week)}
      doc={doc} current={param === week} />
  })}</>
}

/** 관찰 일지: 보고 있는 달 앞뒤 2달씩, 오래된 달부터. */
function ObservationMonthItems() {
  const { pathname } = useLocation()
  const param = /^\/observation\/(\d{4}-(?:0[1-9]|1[0-2]))\/?$/.exec(pathname)?.[1]
  const selected = param ?? todayStr().slice(0, 7)
  const months = [-2, -1, 0, 1, 2].map((n) => addMonths(selected, n))
  const { data } = useSidebarDocs('observation', `${months[0]}-01`, addDays(`${addMonths(months[4], 1)}-01`, -1))
  return <>{months.map((month) => (
    <PeriodLink key={month} type="observation" period={month} label={`${month.slice(0, 4)}년 ${Number(month.slice(5))}월`}
      doc={data?.find((d) => d.period === month)} current={param === month} />
  ))}</>
}

/** 오늘·이번 기간과 전체 목록은 날짜 항목 위의 작은 버튼으로 구분한다. */
function PeriodShortcuts({ tab }: { tab: NavTab }) {
  const { pathname } = useLocation()
  const today = todayStr()
  const currentPeriod = tab.id === 'notice' ? today : tab.id === 'journal' ? isoWeekOf(today) : today.slice(0, 7)
  return (
    <div className="mb-3 flex shrink-0 gap-1.5">
      {tab.menu.map((item, i) => {
        const Icon = item.icon!
        const highlighted = pathname === item.to || (i === 0 && pathname === `/${tab.id}/${currentPeriod}`)
        return (
          <NavLink key={item.label} to={item.to!} end
            className={cn(
              'inline-flex h-8 items-center justify-center gap-1 rounded-md border border-input px-2 text-xs whitespace-nowrap transition-colors hover:bg-sidebar-accent/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              highlighted ? 'bg-sidebar-accent font-medium text-foreground' : 'text-muted-foreground',
            )}
          >
            <Icon className="size-3.5 shrink-0" aria-hidden />{item.label}
          </NavLink>
        )
      })}
    </div>
  )
}

export function Sidebar() {
  const { pathname } = useLocation()
  const active = findActiveTab(pathname)
  const periodTab = ['notice', 'journal', 'observation'].includes(active.id)
  const { width, min, max, setWidth, reset } = useSidebarWidth()
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ x: number; w: number } | null>(null)
  const endDrag = () => {
    drag.current = null
    setDragging(false)
    document.body.style.userSelect = ''
    document.body.style.cursor = ''
  }

  return (
    <aside style={{ width }} className="relative flex h-full shrink-0 flex-col border-r border-sidebar-border bg-sidebar px-3 py-4">
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="사이드바 너비"
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={width}
        tabIndex={0}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId)
          drag.current = { x: e.clientX, w: width }
          setDragging(true)
          document.body.style.userSelect = 'none'
          document.body.style.cursor = 'col-resize'
        }}
        onPointerMove={(e) => { if (drag.current) setWidth(drag.current.w + e.clientX - drag.current.x) }}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onDoubleClick={reset}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft') { e.preventDefault(); setWidth(width - 16) }
          else if (e.key === 'ArrowRight') { e.preventDefault(); setWidth(width + 16) }
        }}
        className={cn(
          'absolute inset-y-0 -right-[3px] z-10 w-1.5 cursor-col-resize touch-none outline-none transition-colors',
          'hover:bg-ring/40 focus-visible:bg-ring/40',
          dragging && 'bg-ring/40',
        )}
      />
      <ScrollReset />
      <div className="px-3 pb-6 text-base font-semibold tracking-tight">CareTrace · DEMO<span className="block text-xs font-normal text-muted-foreground">가상 자료만 입력하세요</span></div>

      <nav aria-label="탭" className="flex flex-col gap-0.5">
        {mainTabs.map((t) => (
          <TabLink key={t.id} tab={t} active={active.id === t.id} />
        ))}
      </nav>

      <nav aria-label={`${active.label} 메뉴`}
        className={cn('my-8 flex-1 px-3', periodTab ? 'flex min-h-0 flex-col' : 'overflow-y-auto')}>
        <div className="mb-1.5 shrink-0 text-xs text-muted-foreground/70">{active.label}</div>
        {periodTab && <PeriodShortcuts tab={active} />}
        <ul className={cn('flex flex-col gap-0.5', periodTab && 'min-h-0 flex-1 overflow-y-auto p-0.5 -m-0.5')}>
          {active.id === 'notice' && <NoticeDateItems />}
          {active.id === 'journal' && <JournalWeekItems />}
          {active.id === 'observation' && <ObservationMonthItems />}
          {!periodTab && active.menu.map((m, i) => (
            <Fragment key={m.label}>
            <li>
              {m.to ? (
                <NavLink
                  to={m.to}
                  end
                  className={({ isActive }) =>
                    cn(
                      'block rounded-md px-2 py-1 text-[13px] text-muted-foreground transition-colors hover:text-foreground',
                      isActive && 'font-medium text-foreground',
                    )
                  }
                >
                  {m.label}
                </NavLink>
              ) : (
                <span className="block px-2 py-1 text-[13px] text-muted-foreground/50">
                  {m.label}
                </span>
              )}
            </li>
            {active.id === 'main' && i === 0 && <ChatRecentItems />}
            </Fragment>
          ))}
        </ul>
        {active.id === 'children' && <SidebarChildren />}
      </nav>

      <nav aria-label="관리" className="flex flex-col gap-0.5 border-t border-sidebar-border pt-3">
        {bottomTabs.map((t) => (
          <TabLink key={t.id} tab={t} active={active.id === t.id} />
        ))}
      </nav>
    </aside>
  )
}
