import type { ApprovalStatus } from '../lib/api'

/** Muted status pills: color only where it carries meaning, otherwise neutral. */

const BASE = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap'

export function DecisionBadge({ decision }: { decision: string }) {
  const tone =
    decision === 'ALLOW'
      ? 'bg-green-50 text-green-700'
      : decision === 'BLOCK'
        ? 'bg-red-50 text-red-700'
        : 'bg-amber-50 text-amber-800'
  return <span className={`${BASE} ${tone}`}>{decision.replace('_', ' ')}</span>
}

export function ApprovalStatusBadge({ status }: { status: ApprovalStatus }) {
  const tone =
    status === 'approved'
      ? 'bg-green-50 text-green-700'
      : status === 'pending'
        ? 'bg-amber-50 text-amber-800'
        : status === 'blocked'
          ? 'bg-red-50 text-red-700'
          : 'bg-gray-100 text-gray-500'
  return <span className={`${BASE} ${tone}`}>{status}</span>
}
