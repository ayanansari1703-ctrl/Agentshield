import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { DECISION_EXPLANATIONS, eventLabel, explain } from '../lib/reasons'
import { useLoad, formatTime } from '../lib/useLoad'
import { ApprovalStatusBadge, DecisionBadge } from '../components/Badges'
import { ErrorState, Loading } from '../components/StateViews'

const LABEL = 'text-xs font-medium tracking-wide text-gray-500 uppercase'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className={LABEL}>{label}</dt>
      <dd className="mt-1 text-sm text-gray-900 break-words">{children}</dd>
    </div>
  )
}

const CARD = 'mt-6 rounded-xl border border-gray-200 bg-gray-50 p-4'

function Arguments({ args }: { args: Record<string, unknown> }) {
  const entries = Object.entries(args)
  if (entries.length === 0) return <p className="text-sm text-gray-400">No arguments.</p>
  return (
    <dl className="space-y-3">
      {entries.map(([name, value]) => (
        <div key={name}>
          <dt className={LABEL}>{name}</dt>
          <dd className="mt-1 rounded-lg bg-white px-3 py-2 font-mono text-sm whitespace-pre-wrap break-all">
            {typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function Detail({ value }: { value: unknown }) {
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return <span className="font-mono text-xs text-gray-400 break-all">{text}</span>
}

export default function ActionDetailsPage() {
  const { id } = useParams()
  const [state, reload] = useLoad(() => api.action(id ?? ''), [id])

  if (state.status === 'loading') return <Loading label="Loading the action…" />
  if (state.status === 'error') {
    return (
      <div>
        <ErrorState message={state.message} onRetry={reload} />
        <Link to="/" className="mt-4 inline-block text-sm text-gray-500 hover:text-gray-900 underline">Back to overview</Link>
      </div>
    )
  }

  const action = state.data
  const explanation = explain(action.reason_code)
  const isMasked = JSON.stringify(action.arguments).includes('[REDACTED:')

  return (
    <div>
      <Link to="/" className="text-sm text-gray-500 hover:text-gray-900 underline">← Overview</Link>

      <div className="mt-2 flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-2xl font-semibold">{action.tool}</h1>
        <DecisionBadge decision={action.decision} />
        <span className="text-sm text-gray-500">action #{action.id}</span>
      </div>

      <p className="mt-3 text-gray-200">{action.reason}</p>
      {explanation && <p className="mt-1 text-sm text-gray-400">{explanation}</p>}
      <p className="mt-1 text-sm text-gray-500">{DECISION_EXPLANATIONS[action.decision]}</p>

      <dl className={CARD + ' grid gap-4 sm:grid-cols-2 lg:grid-cols-3'}>
        <Field label="Status">{action.status}</Field>
        <Field label="Requested by">{action.user}</Field>
        <Field label="Time">{formatTime(action.created_at)}</Field>
        <Field label="Reason code">{action.reason_code ?? 'none'}</Field>
        <Field label="Policy version">{action.policy_version || 'unknown'}</Field>
      </dl>

      <section className={CARD} aria-labelledby="args-heading">
        <h2 id="args-heading" className="text-lg font-semibold">Arguments</h2>
        {isMasked && (
          <p className="mt-1 text-sm text-amber-800">
            Secrets and personal data are masked here. The gateway keeps the original only to run an approved call.
          </p>
        )}
        <div className="mt-3"><Arguments args={action.arguments} /></div>
      </section>

      {action.approval_status && (
        <section className={CARD} aria-labelledby="approval-heading">
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="approval-heading" className="text-lg font-semibold">Approval</h2>
            <ApprovalStatusBadge status={action.approval_status} />
          </div>
          <dl className="mt-3 grid gap-4 sm:grid-cols-2">
            {action.expires_at && <Field label="Window closes">{formatTime(action.expires_at)}</Field>}
            {action.approver && <Field label="Decided by">{action.approver}</Field>}
          </dl>
          {action.approval_comment && (
            <p className="mt-3 rounded-lg bg-white px-3 py-2 text-sm whitespace-pre-wrap">{action.approval_comment}</p>
          )}
        </section>
      )}

      <section className={CARD} aria-labelledby="audit-heading">
        <h2 id="audit-heading" className="text-lg font-semibold">What happened</h2>
        {action.audit.length === 0 ? (
          <p className="mt-2 text-sm text-gray-400">No audit events recorded for this action.</p>
        ) : (
          <ol className="mt-3 space-y-2">
            {action.audit.map((event) => (
              <li key={event.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
                <span className="w-44 text-gray-500">{formatTime(event.created_at)}</span>
                <span className="text-gray-900">{eventLabel(event.event_type)}</span>
                {event.actor && <span className="text-gray-400">by {event.actor}</span>}
              </li>
            ))}
          </ol>
        )}
      </section>

      {action.details && Object.keys(action.details).length > 0 && (
        <section className={CARD} aria-labelledby="details-heading">
          <h2 id="details-heading" className="text-lg font-semibold">Decision details</h2>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2">
            {Object.entries(action.details).map(([name, value]) => (
              <Field key={name} label={name}><Detail value={value} /></Field>
            ))}
          </dl>
        </section>
      )}

    </div>
  )
}
