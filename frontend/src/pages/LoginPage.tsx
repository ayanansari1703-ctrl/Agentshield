import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { setToken } from '../lib/auth'
import { useOptionalSession } from '../lib/session'

const INPUT_CLASS =
  'mt-1 block w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-gray-900 placeholder:text-gray-400 focus:border-gray-900 focus:outline-none'

export default function LoginPage() {
  const { session, signIn } = useOptionalSession()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      // The server checks the credentials; this page only shows its answer.
      const response = await api.login(username, password)
      const next = { token: response.access_token, user: response.user }
      setToken(next.token)
      signIn(next)
      // Return to the page the visitor was trying to reach before signing in.
      const from = (location.state as { from?: string } | null)?.from
      navigate(from && from.startsWith('/') && !from.startsWith('/login') ? from : '/', { replace: true })
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? 'Incorrect username or password.'
          : 'Sign-in failed. Check that the backend is running.',
      )
    } finally {
      setPending(false)
    }
  }

  // Already signed in: nothing to do here.
  if (session !== null && !pending) return <Navigate to="/" replace />

  return (
    <main className="flex min-h-screen items-center justify-center bg-white px-4 antialiased">
      <section className="w-full max-w-sm">
        <p className="text-xs font-medium tracking-widest text-gray-500 uppercase">AgentShield</p>
        <h1 className="mt-1 text-2xl font-semibold text-gray-900">Sign in</h1>

        <form onSubmit={handleSubmit} className="mt-8 space-y-4">
          <label className="block text-sm text-gray-600">
            Username
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
              autoComplete="username"
              className={INPUT_CLASS}
            />
          </label>

          <label className="block text-sm text-gray-600">
            Password
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              autoComplete="current-password"
              className={INPUT_CLASS}
            />
          </label>

          {error && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={pending}
            className="w-full rounded-lg bg-gray-900 px-4 py-2 font-medium text-white transition-colors hover:bg-gray-700 disabled:opacity-50"
          >
            {pending ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  )
}
