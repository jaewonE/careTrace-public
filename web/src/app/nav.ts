import {
  BookOpen,
  CalendarCheck,
  Eye,
  MessageSquare,
  List,
  NotebookPen,
  Settings,
  Users,
  type LucideIcon,
} from 'lucide-react'

// 탭과 고정 메뉴. 날짜 항목은 Sidebar에서 표시 기간에 맞춰 만든다.

export interface MenuItem {
  label: string
  icon?: LucideIcon
  /** 없으면 아직 이동할 곳이 없는 항목(흐리게 보인다) */
  to?: string
}

export interface NavTab {
  id: string
  label: string
  to: string
  icon: LucideIcon
  /** 이 경로들 아래에 있으면 이 탭이 활성 */
  prefixes: string[]
  /** 탭이 활성일 때 사이드바 가운데에 보이는 메뉴 */
  menu: MenuItem[]
}

export const mainTabs: NavTab[] = [
  {
    id: 'main',
    label: '메인',
    to: '/',
    icon: MessageSquare,
    prefixes: ['/chat', '/chats'],
    menu: [{ label: '새 대화', to: '/' }, { label: '지난 대화 전체 보기', to: '/chats' }],
  },
  {
    id: 'notice',
    label: '알림장',
    to: '/notice',
    icon: NotebookPen,
    prefixes: ['/notice'],
    menu: [{ label: '오늘', to: '/notice', icon: CalendarCheck }, { label: '전체 목록', to: '/notice/list', icon: List }],
  },
  {
    id: 'journal',
    label: '보육 일지',
    to: '/journal',
    icon: BookOpen,
    prefixes: ['/journal'],
    menu: [{ label: '이번 주', to: '/journal', icon: CalendarCheck }, { label: '전체 목록', to: '/journal/list', icon: List }],
  },
  {
    id: 'observation',
    label: '관찰 일지',
    to: '/observation',
    icon: Eye,
    prefixes: ['/observation'],
    menu: [{ label: '이번 달', to: '/observation', icon: CalendarCheck }, { label: '전체 목록', to: '/observation/list', icon: List }],
  },
]

export const bottomTabs: NavTab[] = [
  {
    id: 'children',
    label: '아이 관리',
    to: '/children',
    icon: Users,
    prefixes: ['/children'],
    menu: [{ label: '아이 목록', to: '/children' }, { label: '반 관리', to: '/children/terms' }],
  },
  {
    id: 'settings',
    label: '설정',
    to: '/settings',
    icon: Settings,
    prefixes: ['/settings'],
    menu: [
      { label: '일반', to: '/settings' },
      { label: '정책 개정', to: '/settings/policy' },
    ],
  },
]

export const allTabs: NavTab[] = [...mainTabs, ...bottomTabs]

function under(pathname: string, prefix: string) {
  return pathname === prefix || pathname.startsWith(prefix + '/')
}

/** 현재 경로가 속한 탭. 하위 경로에서도 같은 탭을 돌려준다. */
export function findActiveTab(pathname: string): NavTab {
  if (pathname === '/') return mainTabs[0]
  return (
    allTabs.find((t) => t.prefixes.some((p) => under(pathname, p)) || under(pathname, t.to)) ??
    mainTabs[0]
  )
}
