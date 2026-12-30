import { useEffect, useState } from 'react'
import { ApiError } from './api'

export type LoadState<T> =
  | { status: 'loading' }
  | { status: 'loaded'; data: T }
  | { status: 'error'; message: string }

export function errorMessage(error: unknown): string {
  return error instanceof ApiError || error instanceof Error ? error.message : String(error)
}

/** Runs `load` whenever something in `deps` changes. Returns the state and a `reload`
 *  function for retrying after an error or refreshing after a change. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]): [LoadState<T>, () => void] {
  const [state, setState] = useState<LoadState<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let stale = false
    setState({ status: 'loading' })
    load().then(
      (data) => {
        if (!stale) setState({ status: 'loaded', data })
      },
      (error: unknown) => {
        if (!stale) setState({ status: 'error', message: errorMessage(error) })
      },
    )
    return () => {
      stale = true
    }
    // `load` is recreated on every render by its caller; `deps` is what decides when to run it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt])

  return [state, () => setAttempt((n) => n + 1)]
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString()
}
