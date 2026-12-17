import { Route, Routes } from 'react-router-dom'
import { Layout } from '@/app/Layout'
import { NotFound } from '@/app/NotFound'
import { ChatHome } from '@/features/chat/ChatHome'
import { ChatList } from '@/features/chat/ChatList'
import { ChatSession } from '@/features/chat/ChatSession'
import { ChildDetail } from '@/features/children/ChildDetail'
import { ChildrenList } from '@/features/children/ChildrenList'
import { Terms } from '@/features/children/Terms'
import { JournalList } from '@/features/journal/JournalList'
import { JournalHome } from '@/features/journal/JournalHome'
import { JournalWeek } from '@/features/journal/JournalWeek'
import { NoticeDay } from '@/features/notice/NoticeDay'
import { NoticeList } from '@/features/notice/NoticeList'
import { NoticeHome } from '@/features/notice/NoticeHome'
import { ObservationHome } from '@/features/observation/ObservationHome'
import { ObservationList } from '@/features/observation/ObservationList'
import { ObservationMonth } from '@/features/observation/ObservationMonth'
import { PolicyDetail } from '@/features/settings/PolicyDetail'
import { PolicyList } from '@/features/settings/PolicyList'
import { SettingsGeneral } from '@/features/settings/SettingsGeneral'

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<ChatHome />} />
        <Route path="chat/:id" element={<ChatSession />} />
        <Route path="chats" element={<ChatList />} />
        <Route path="notice" element={<NoticeHome />} />
        <Route path="notice/list" element={<NoticeList />} />
        <Route path="notice/:date" element={<NoticeDay />} />
        <Route path="journal" element={<JournalHome />} />
        <Route path="journal/list" element={<JournalList />} />
        <Route path="journal/:week" element={<JournalWeek />} />
        <Route path="observation" element={<ObservationHome />} />
        <Route path="observation/list" element={<ObservationList />} />
        <Route path="observation/:month" element={<ObservationMonth />} />
        <Route path="children" element={<ChildrenList />} />
        <Route path="children/terms" element={<Terms />} />
        <Route path="children/:id" element={<ChildDetail />} />
        <Route path="settings" element={<SettingsGeneral />} />
        <Route path="settings/policy" element={<PolicyList />} />
        <Route path="settings/policy/:id" element={<PolicyDetail />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
