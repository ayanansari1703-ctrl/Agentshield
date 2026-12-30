import { createContext, useContext } from 'react'
import type { Session } from './api'

type SessionValue = {
  /** undefined while a saved token is being checked; null when signed out. */
  session: Session | null
  signIn: (session: Session) => void
  logout: () => void
}

/** Who is signed in. Pages read the role from here only to choose what to show — the
 *  backend decides what is allowed (AGENTS.md rule 1). */
export const SessionContext = createContext<SessionValue | null>(null)

function useSessionValue(): SessionValue {
  const value = useContext(SessionContext)
  if (value === null) throw new Error('session context is missing')
  return value
}

/** The session where nobody may be signed in yet (the sign-in page). */
export const useOptionalSession = useSessionValue

/** The session inside the signed-in area of the app (behind RequireSession). */
export function useSession(): SessionValue & { session: Session } {
  const value = useSessionValue()
  if (value.session === null) throw new Error('nobody is signed in')
  return value as SessionValue & { session: Session }
}
