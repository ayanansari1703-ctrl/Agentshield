import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../lib/api'

type HealthState =
  | { state: 'checking' }
  | { state: 'healthy' }
  | { state: 'unreachable'; detail: string }

const LABEL: Record<HealthState['state'], string> = {
  checking: 'Checking backend…',
  healthy: 'Backend healthy',
  unreachable: 'Backend unreachable',
}

const DOT: Record<HealthState['state'], string> = {
  checking: 'bg-gray-300',
  healthy: 'bg-green-500',
  unreachable: 'bg-red-500',
}

export default function HealthCard() {
  const [health, setHealth] = useState<HealthState>({ state: 'checking' })

  const checkHealth = useCallback(async () => {
    setHealth({ state: 'checking' })
    try {
      await api.health()
      setHealth({ state: 'healthy' })
    } catch (error) {
      const detail = error instanceof ApiError ? error.message : String(error)
      setHealth({ state: 'unreachable', detail })
    }
  }, [])

  useEffect(() => {
    void checkHealth()
  }, [checkHealth])

  return (
    <section className="rounded-xl border border-gray-200 p-4">
      <div role="status" className="flex items-center gap-2.5 px-1 py-1">
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${DOT[health.state]}`} />
        <div className="min-w-0">
          <p className="text-sm text-gray-900">{LABEL[health.state]}</p>
          {health.state === 'unreachable' && (
            <p className="truncate text-xs text-red-600">{health.detail}</p>
          )}
        </div>
      </div>
      <button
        type="button"
        onClick={() => void checkHealth()}
        disabled={health.state === 'checking'}
        className="mt-3 w-full rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-50 hover:text-gray-900 disabled:opacity-50"
      >
        Refresh
      </button>
    </section>
  )
}
