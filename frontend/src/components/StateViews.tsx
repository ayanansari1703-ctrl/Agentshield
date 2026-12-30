import type { ReactNode } from 'react'

const WRAPPER =
  'flex flex-col items-center justify-center gap-2 rounded-xl border border-gray-200 bg-gray-50 px-4 py-10 text-center'

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className={WRAPPER}>
      <span aria-hidden className="h-5 w-5 animate-spin rounded-full border-2 border-gray-300 border-t-gray-600" />
      <p className="text-sm text-gray-500">{label}</p>
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className={`${WRAPPER} border-red-200`}>
      <p className="font-medium text-gray-900">Something went wrong</p>
      <p className="max-w-md text-sm break-words text-gray-500">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-2 rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-700"
        >
          Try again
        </button>
      )}
    </div>
  )
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className={WRAPPER}>
      <p className="font-medium text-gray-900">{title}</p>
      {hint && <p className="max-w-md text-sm text-gray-500">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}
