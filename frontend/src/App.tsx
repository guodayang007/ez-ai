import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom'
import { AdminOnly, homePath, Layout } from './components/Layout'
import { Empty } from './components/States'
import { ToastProvider } from './components/Toast'
import { OverviewPage } from './admin/OverviewPage'
import { SettingsPage } from './admin/SettingsPage'
import { WorkflowListPage } from './workflows/WorkflowListPage'
import { WorkflowEditorPage } from './workflows/WorkflowEditorPage'
import { ExecutionListPage } from './executions/ExecutionListPage'
import { ExecutionDetailPage } from './executions/ExecutionDetailPage'
import { DebugPage } from './executions/debug/DebugPage'
import { CatalogPage } from './user/CatalogPage'
import { PointsPage } from './user/PointsPage'
import { PaymentProfilePage } from './user/PaymentProfilePage'
import { UserProvider, useUser } from './user/UserContext'

function Home() {
  const { userId } = useUser()
  return <Navigate to={homePath(userId)} replace />
}

const router = createBrowserRouter([
  {
    path: '/',
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      { path: 'overview', element: <AdminOnly><OverviewPage /></AdminOnly> },
      { path: 'workflows', element: <AdminOnly><WorkflowListPage /></AdminOnly> },
      { path: 'workflows/:id', element: <AdminOnly><WorkflowEditorPage /></AdminOnly> },
      { path: 'executions', element: <ExecutionListPage /> },
      { path: 'executions/:id', element: <ExecutionDetailPage /> },
      { path: 'executions/:id/debug', element: <AdminOnly><DebugPage /></AdminOnly> },
      { path: 'catalog', element: <CatalogPage /> },
      { path: 'points', element: <PointsPage /> },
      { path: 'payment-profile', element: <PaymentProfilePage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <div className="card"><Empty>页面不存在</Empty></div> },
    ],
  },
])

export function App() {
  return (
    <ToastProvider>
      <UserProvider>
        <RouterProvider router={router} />
      </UserProvider>
    </ToastProvider>
  )
}
