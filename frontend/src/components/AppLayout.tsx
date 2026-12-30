import { NavLink, Outlet } from 'react-router-dom'
import { useSession } from '../lib/session'
import HealthCard from './HealthCard'

const LINK =
  'rounded-lg px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-100 hover:text-gray-900'
const LINK_ACTIVE = 'bg-gray-100 font-medium text-gray-900'

function Sidebar() {
  const { session } = useSession()
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      <NavLink to="/" end className={({ isActive }) => `${LINK} ${isActive ? LINK_ACTIVE : ''}`}>
        Overview
      </NavLink>
      <NavLink to="/tasks" className={({ isActive }) => `${LINK} ${isActive ? LINK_ACTIVE : ''}`}>
        Task console
      </NavLink>
      {session.user.role === 'manager' && (
        <>
          <NavLink to="/approvals" className={({ isActive }) => `${LINK} ${isActive ? LINK_ACTIVE : ''}`}>
            Approvals
          </NavLink>
          <NavLink to="/attack-lab" className={({ isActive }) => `${LINK} ${isActive ? LINK_ACTIVE : ''}`}>
            Attack Lab
          </NavLink>
        </>
      )}
      <NavLink to="/audit" className={({ isActive }) => `${LINK} ${isActive ? LINK_ACTIVE : ''}`}>
        Audit history
      </NavLink>
    </nav>
  )
}

export default function AppLayout() {
  const { session, logout } = useSession()
  return (
    <div className="min-h-screen bg-white text-gray-900 antialiased">
      <header className="border-b border-gray-200">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <p className="text-xs font-medium tracking-widest text-gray-500 uppercase">AgentShield</p>
          <div className="flex items-center gap-3">
            <p className="text-sm text-gray-600">
              {session.user.username}
              <span className="ml-2 rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-500">
                {session.user.role}
              </span>
            </p>
            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-50 hover:text-gray-900"
            >
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-5xl gap-8 px-4 py-8 md:grid-cols-[13rem_1fr]">
        <aside className="md:sticky md:top-8 md:self-start">
          <Sidebar />
          <div className="mt-8 hidden md:block">
            <HealthCard />
          </div>
        </aside>
        <div className="min-w-0">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
