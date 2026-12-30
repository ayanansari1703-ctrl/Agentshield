import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { useLoad, formatTime } from '../lib/useLoad'
import { DecisionBadge } from '../components/Badges'
import { EmptyState, ErrorState, Loading } from '../components/StateViews'

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border border-gray-200 p-4">
      <p className="text-3xl font-semibold text-gray-900">{value}</p>
      <p className="mt-1 text-sm text-gray-500">{label}</p>
    </div>
  )
}

export default function OverviewPage() {
  const [state, reload] = useLoad(() => api.overview(), [])

  return (
    <div>
      <h1 className="text-2xl font-semibold">Overview</h1>
      <p className="mt-1 text-sm text-gray-500">What the gateway has decided so far.</p>

      {state.status === 'loading' && <div className="mt-6"><Loading label="Counting decisions…" /></div>}
      {state.status === 'error' && <div className="mt-6"><ErrorState message={state.message} onRetry={reload} /></div>}
      {state.status === 'loaded' && (
        <>
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Allowed" value={state.data.allowed} />
            <Tile label="Blocked" value={state.data.blocked} />
            <Tile label="Pending approval" value={state.data.pending} />
            <Tile label="Decided approvals" value={state.data.decided} />
          </div>

          <section aria-labelledby="recent-heading" className="mt-8">
            <div className="flex items-center justify-between">
              <h2 id="recent-heading" className="text-lg font-semibold">Recent actions</h2>
              <button type="button" onClick={reload} className="text-sm text-gray-500 hover:text-gray-900">
                Refresh
              </button>
            </div>
            {state.data.recent.length === 0 ? (
              <div className="mt-3">
                <EmptyState
                  title="No actions yet"
                  hint="Give the agent a task in the task console and its decisions will appear here."
                  action={<Link to="/tasks" className="text-sm text-gray-500 underline hover:text-gray-900">Go to the task console</Link>}
                />
              </div>
            ) : (
              <ul className="mt-3 divide-y divide-gray-100 rounded-xl border border-gray-200">
                {state.data.recent.map((action) => (
                  <li key={action.id}>
                    <Link
                      to={`/actions/${action.id}`}
                      className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 transition-colors hover:bg-gray-50"
                    >
                      <span className="w-14 text-sm text-gray-400">#{action.id}</span>
                      <DecisionBadge decision={action.decision} />
                      <span className="font-mono text-sm">{action.tool}</span>
                      <span className="min-w-0 flex-1 truncate text-sm text-gray-500">{action.reason}</span>
                      <span className="text-xs text-gray-400">{action.user} · {formatTime(action.created_at)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}
