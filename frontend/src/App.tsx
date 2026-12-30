import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { api, type Session } from './lib/api'
import { clearToken, getToken } from './lib/auth'
import { SessionContext, useOptionalSession } from './lib/session'
import AppLayout from './components/AppLayout'
import ActionDetailsPage from './pages/ActionDetailsPage'
import AttackLabPage from './pages/AttackLabPage'
import ApprovalsPage from './pages/ApprovalsPage'
import AuditPage from './pages/AuditPage'
import LoginPage from './pages/LoginPage'
import OverviewPage from './pages/OverviewPage'
import TaskConsolePage from './pages/TaskConsolePage'

function Splash({ text }: { text: string }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-white text-gray-500">{text}</main>
  )
}

/** Keeps signed-out visitors on the sign-in page and remembers where they were heading. */
function RequireSession() {
  // Tolerant read: being signed out is the normal case here, not an error.
  const { session } = useOptionalSession()
  const location = useLocation()
  if (session === null) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return <Outlet />
}

/** The server alone decides whether a saved session is valid: undefined while it is being
 *  checked, null when signed out, the session when signed in. */
function SessionBoundary({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null | undefined>(() => (getToken() ? undefined : null))

  useEffect(() => {
    const token = getToken()
    if (!token) return
    api
      .me()
      .then((user) => setSession({ token, user }))
      .catch(() => {
        clearToken()
        setSession(null)
      })
  }, [])

  if (session === undefined) return <Splash text="Restoring session…" />
  return (
    <SessionContext.Provider
      value={{
        session,
        signIn: (next: Session) => setSession(next),
        logout: () => {
          clearToken()
          setSession(null)
        }
      }}
    >
      {children}
    </SessionContext.Provider>
  )
}

function NotFoundPage() {
  return (
    <div>
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-gray-400">That address does not exist.</p>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <SessionBoundary>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireSession />}>
            <Route element={<AppLayout />}>
              <Route index element={<OverviewPage />} />
              <Route path="tasks" element={<TaskConsolePage />} />
              <Route path="approvals" element={<ApprovalsPage />} />
              <Route path="audit" element={<AuditPage />} />
              <Route path="attack-lab" element={<AttackLabPage />} />
              <Route path="actions/:id" element={<ActionDetailsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
      </SessionBoundary>
    </BrowserRouter>
  )
}
