import { Outlet } from 'react-router-dom'
import { Sidebar } from '@/app/Sidebar'
import { ToastProvider } from '@/components/ui/toast'

export function Layout() {
  return (
    <ToastProvider>
      <div className="flex h-full">
        <Sidebar />
        <main className="min-w-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </ToastProvider>
  )
}
