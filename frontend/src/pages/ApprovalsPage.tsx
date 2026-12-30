import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Approval, type ApprovalDecisionResult, type ApprovalFilter } from '../lib/api'
import { useSession } from '../lib/session'
import { errorMessage, formatTime, useLoad } from '../lib/useLoad'
import { ApprovalStatusBadge } from '../components/Badges'
import { EmptyState, ErrorState, Loading } from '../components/StateViews'

const FILTERS: ApprovalFilter[] = ['pending', 'approved', 'rejected', 'expired', 'blocked', 'all']

const TAB = 'rounded-lg px-3 py-1.5 text-sm font-medium capitalize transition-colors'

function outcomeText(result: ApprovalDecisionResult): string {
  if (result.status === 'approved') return result.executed ? 'Approved. The action ran.' : 'Approved, but it did not run.'
  if (result.status === 'rejected') return 'Rejected. The action will not run.'
  return `Approved, but the gateway blocked it before it ran (${result.reason_code ?? 'unknown reason'}).`
}

function Reviewer({
  approval,
  onDecided,
}: {
  approval: Approval
  onDecided: (message: string) => void
}) {
  const { session } = useSession()
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const own = approval.requester === session.user.username
  const expired = approval.status === 'pending' && new Date(approval.expires_at) <= new Date()

  async function decide(decision: 'approve' | 'reject') {
    setBusy(decision)
    setError(null)
    try {
      const result = await api.decideApproval(approval.action_request_id, decision, comment)
      onDecided(outcomeText(result))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4">
      <h2 className="text-lg font-semibold">Review request #{approval.action_request_id}</h2>
      <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
        <div><dt className="text-gray-500">Tool</dt><dd className="font-mono">{approval.tool}</dd></div>
        <div><dt className="text-gray-500">Requested by</dt><dd>{approval.requester}</dd></div>
        <div><dt className="text-gray-500">Requested at</dt><dd>{formatTime(approval.created_at)}</dd></div>
        <div><dt className="text-gray-500">Window closes</dt><dd>{formatTime(approval.expires_at)}</dd></div>
      </dl>

      <h3 className="mt-4 text-sm font-medium text-gray-400">Exactly what will run</h3>
      <dl className="mt-2 space-y-2">
        {Object.entries(approval.arguments).map(([name, value]) => (
          <div key={name}>
            <dt className="font-mono text-xs text-gray-500">{name}</dt>
            <dd className="mt-0.5 rounded-lg bg-gray-50 px-3 py-2 font-mono text-sm whitespace-pre-wrap break-all">
              {typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-gray-500">
        Approving runs the call with these stored arguments, after the gateway re-checks permissions.
      </p>

      {approval.status === 'pending' ? (
        own || expired ? (
          <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
            {own ? 'You cannot approve your own request.' : 'The approval window has closed for this request.'}
          </p>
        ) : (
          <form
            className="mt-4 space-y-3"
            onSubmit={(event) => {
              event.preventDefault()
              void decide('approve')
            }}
          >
            <label className="block text-sm text-gray-600">
              Comment (optional)
              <textarea
                value={comment}
                onChange={(event) => setComment(event.target.value)}
                maxLength={2000}
                rows={2}
                className="mt-1 block w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 focus:border-gray-900 focus:outline-none"
              />
            </label>
            {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
            <div className="flex gap-2">
              <button type="submit" disabled={busy !== null} className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800 disabled:opacity-50">
                {busy === 'approve' ? 'Approving…' : 'Approve'}
              </button>
              <button
                type="button"
                onClick={() => void decide('reject')}
                disabled={busy !== null}
                className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-500 disabled:opacity-50"
              >
                {busy === 'reject' ? 'Rejecting…' : 'Reject'}
              </button>
            </div>
          </form>
        )
      ) : (
        <p className="mt-4 text-sm text-gray-400">This request has already been decided.</p>
      )}
    </div>
  )
}

export default function ApprovalsPage() {
  const { session } = useSession()
  const [filter, setFilter] = useState<ApprovalFilter>('pending')
  const [selected, setSelected] = useState<Approval | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [state, reload] = useLoad(() => api.approvals(filter), [filter])

  // The server enforces this too (403); the page just avoids a pointless request.
  if (session.user.role !== 'manager') {
    return (
      <div>
        <h1 className="text-2xl font-semibold">Approvals</h1>
        <EmptyState title="Managers only" hint="Only a manager can review requests that are waiting for approval." />
      </div>
    )
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold">Approvals</h1>
      <p className="mt-1 text-sm text-gray-400">Tool calls the gateway held back until a manager decides.</p>

      <div role="tablist" aria-label="Filter" className="mt-4 flex flex-wrap gap-1 rounded-xl border border-gray-200 bg-gray-50 p-1">
        {FILTERS.map((name) => (
          <button
            key={name}
            role="tab"
            aria-selected={filter === name}
            type="button"
            onClick={() => {
              setFilter(name)
              setSelected(null)
              setNotice(null)
            }}
            className={`${TAB} ${filter === name ? 'bg-gray-900 text-white' : 'text-gray-400 hover:text-white'}`}
          >
            {name}
          </button>
        ))}
      </div>

      {notice && (
        <p role="status" className="mt-4 rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-700">
          {notice}
        </p>
      )}

      {state.status === 'loading' && <div className="mt-4"><Loading label="Loading requests…" /></div>}
      {state.status === 'error' && <div className="mt-4"><ErrorState message={state.message} onRetry={reload} /></div>}
      {state.status === 'loaded' && state.data.length === 0 && (
        <div className="mt-4">
          <EmptyState
            title={filter === 'pending' ? 'Nothing waiting for approval' : `No ${filter === 'all' ? '' : filter + ' '}requests`}
            hint={filter === 'pending' ? 'When the gateway holds a call back, it will show up here.' : undefined}
          />
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_22rem]">
        {state.status === 'loaded' && state.data.length > 0 && (
          <ul className="divide-y divide-gray-100 rounded-xl border border-gray-200 bg-gray-50" aria-label="Requests">
            {state.data.map((approval) => (
              <li key={approval.id}>
                <button
                  type="button"
                  onClick={() => setSelected(approval)}
                  aria-pressed={selected?.id === approval.id}
                  className={`flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left transition-colors hover:bg-gray-50 ${
                    selected?.id === approval.id ? 'bg-gray-100' : ''
                  }`}
                >
                  <ApprovalStatusBadge status={approval.status} />
                  <span className="font-mono text-sm">{approval.tool}</span>
                  <span className="text-sm text-gray-400">{approval.requester}</span>
                  <span className="ml-auto text-xs text-gray-500">{formatTime(approval.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {selected && (
          <div className="lg:row-start-1 lg:col-start-2">
            <Reviewer
              key={`${selected.id}-${selected.status}`}
              approval={selected}
              onDecided={(message) => {
                setNotice(message)
                setSelected(null)
                reload()
              }}
            />
          </div>
        )}
      </div>

      <p className="mt-6 text-xs text-gray-600">
        A request expires 15 minutes after it was made, and can be decided only once.{' '}
        <Link to="/audit" className="text-gray-500 hover:text-gray-900 underline">See the audit history</Link>
      </p>
    </div>
  )
}
