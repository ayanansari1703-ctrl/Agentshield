import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EVENT_LABELS, eventLabel } from '../lib/reasons'
import { formatTime, useLoad } from '../lib/useLoad'
import { EmptyState, ErrorState, Loading } from '../components/StateViews'

const PAGE = 50

export default function AuditPage() {
  const [eventType, setEventType] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const [state, reload] = useLoad(() => api.audit({ eventType: eventType || undefined, limit, offset: 0 }), [eventType, limit])

  return (
    <div>
      <h1 className="text-2xl font-semibold">Audit history</h1>
      <p className="mt-1 text-sm text-gray-500">Every decision, approval and execution the gateway recorded.</p>

      <form className="mt-4 flex flex-wrap items-center gap-2" onSubmit={(event) => event.preventDefault()}>
        <label className="text-sm text-gray-600">
          Event type{' '}
          <select
            value={eventType}
            onChange={(event) => {
              setEventType(event.target.value)
              setLimit(PAGE)
            }}
            className="ml-1 rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-sm focus:border-gray-900 focus:outline-none"
          >
            <option value="">All events</option>
            {Object.entries(EVENT_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <button type="button" onClick={reload} className="ml-auto text-sm text-gray-500 hover:text-gray-900">Refresh</button>
      </form>

      {state.status === 'loading' && <div className="mt-4"><Loading label="Loading events…" /></div>}
      {state.status === 'error' && <div className="mt-4"><ErrorState message={state.message} onRetry={reload} /></div>}
      {state.status === 'loaded' && state.data.items.length === 0 && (
        <div className="mt-4">
          <EmptyState
            title="No audit events"
            hint={eventType ? 'Nothing of that kind has happened yet.' : 'Once the gateway decides something, it will be recorded here.'}
          />
        </div>
      )}

      {state.status === 'loaded' && state.data.items.length > 0 && (
        <>
          <div className="mt-4 overflow-x-auto rounded-xl border border-gray-200">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-gray-400 uppercase">
                <tr className="border-b border-gray-200">
                  <th className="px-4 py-2 font-medium">Time</th>
                  <th className="px-4 py-2 font-medium">Event</th>
                  <th className="px-4 py-2 font-medium">Actor</th>
                  <th className="px-4 py-2 font-medium">Action</th>
                  <th className="px-4 py-2 font-medium">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {state.data.items.map((event) => (
                  <tr key={event.id} className="align-top hover:bg-gray-50">
                    <td className="px-4 py-2 whitespace-nowrap text-gray-500">{formatTime(event.created_at)}</td>
                    <td className="px-4 py-2 text-gray-900">{eventLabel(event.event_type)}</td>
                    <td className="px-4 py-2 text-gray-500">{event.actor ?? 'system'}</td>
                    <td className="px-4 py-2">
                      {event.action_request_id === null ? (
                        <span className="text-gray-400">—</span>
                      ) : (
                        <Link to={`/actions/${event.action_request_id}`} className="font-mono underline hover:text-gray-900">
                          {event.tool ?? 'action'} #{event.action_request_id}
                        </Link>
                      )}
                    </td>
                    <td className="max-w-md px-4 py-2 font-mono text-xs text-gray-400 break-all">
                      {event.detail ? JSON.stringify(event.detail) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center justify-between text-sm text-gray-500">
            <p>Showing {state.data.items.length} of {state.data.total}</p>
            {state.data.items.length < state.data.total && (
              <button
                type="button"
                onClick={() => setLimit((n) => n + PAGE)}
                className="rounded-lg border border-gray-200 px-3 py-1.5 font-medium hover:bg-gray-50"
              >
                Load more
              </button>
            )}
          </div>
        </>
      )}
    </div>
  )
}
