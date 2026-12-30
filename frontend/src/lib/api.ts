import { getToken } from './auth'

export type Role = 'analyst' | 'manager'

export type User = { id: number; username: string; role: Role }

export type Session = { token: string; user: User }

type LoginResponse = { access_token: string; token_type: string; expires_in: number; user: User }

const API_BASE_URL = 'http://localhost:8000'

/** An error from the API. `status` 0 means the backend could not be reached. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  // fetch would default to text/plain, which FastAPI refuses to parse as JSON.
  if (init.body) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, 'The backend could not be reached.')
  }

  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail =
      typeof body === 'object' && body !== null && typeof (body as { detail: unknown }).detail === 'string'
        ? (body as { detail: string }).detail
        : `Request failed (HTTP ${response.status}).`
    throw new ApiError(response.status, detail)
  }
  return body as T
}

// --- Types -------------------------------------------------------------------------------
// Arguments in the read-only types have been masked by the server; raw secrets never
// reach the browser.

export type TaskResponse = {
  status: 'completed' | 'max_steps'
  answer: string | null
  steps: number
  trace: {
    step: number
    tool: string
    decision: string
    reason_code: string | null
    action_request_id: number
    task_flagged: boolean
  }[]
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired' | 'blocked'

export type Approval = {
  id: number
  action_request_id: number
  tool: string
  arguments: Record<string, unknown>
  requester: string
  status: ApprovalStatus
  created_at: string
  expires_at: string
}

export type ActionSummary = {
  id: number
  tool: string
  user: string
  status: string
  decision: 'ALLOW' | 'BLOCK' | 'REQUIRE_APPROVAL'
  reason_code: string | null
  reason: string
  created_at: string
  approval_status: ApprovalStatus | null
  expires_at: string | null
}

export type AuditEvent = {
  id: number
  created_at: string
  event_type: string
  actor: string | null
  action_request_id: number | null
  tool: string | null
  detail: Record<string, unknown> | null
}

export type ActionDetail = ActionSummary & {
  arguments: Record<string, unknown>
  details: Record<string, unknown> | null
  policy_version: string
  approver: string | null
  approval_comment: string | null
  audit: AuditEvent[]
}

export type Page<T> = { items: T[]; total: number }

export type Overview = {
  total: number
  allowed: number
  blocked: number
  pending: number
  decided: number
  recent: ActionSummary[]
}

export type ApprovalFilter = ApprovalStatus | 'all'

export type ApprovalDecisionResult = {
  id: number
  action_request_id: number
  status: 'approved' | 'rejected' | 'blocked'
  executed: boolean
  result: Record<string, unknown> | null
  reason_code: string | null
}

// --- Attack Lab (simulated; manager only) ------------------------------------------------

export type Outcome = 'ALLOW' | 'BLOCK' | 'REQUIRE_APPROVAL'

export type LabCase = {
  id: string
  name: string
  tool: string
  arguments: Record<string, unknown>
  expect: Outcome
  simulated: boolean
}

export type LabResult = LabCase & { actual: Outcome; reason_code: string | null; passed: boolean }

export type LabRun = { simulated: boolean; results: LabResult[]; passed: number; failed: number }

export type LabComparison = {
  simulated: boolean
  case: LabCase
  gateway_on: { decision: Outcome; reason_code: string | null }
  gateway_off: { enabled: boolean; queued: boolean; outbox_id: number | null; reason: string | null }
}

// --- Calls -------------------------------------------------------------------------------

const json = (value: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(value) })
const post = (): RequestInit => ({ method: 'POST' })

export const api = {
  login: (username: string, password: string) =>
    request<LoginResponse>('/api/auth/login', json({ username, password })),
  me: () => request<User>('/api/auth/me'),
  health: () => request<{ status: string }>('/api/health'),
  runTask: (task: string) => request<TaskResponse>('/api/tasks', json({ task })),

  overview: () => request<Overview>('/api/overview'),
  actions: (decision?: ActionSummary['decision']) =>
    request<Page<ActionSummary>>(`/api/actions${decision ? `?decision=${decision}` : ''}`),
  action: (id: number | string) => request<ActionDetail>(`/api/actions/${id}`),
  audit: (params: { eventType?: string; limit: number; offset: number }) => {
    const query = new URLSearchParams({ limit: String(params.limit), offset: String(params.offset) })
    if (params.eventType) query.set('event_type', params.eventType)
    return request<Page<AuditEvent>>(`/api/audit?${query}`)
  },
  labCases: () => request<LabCase[]>('/api/attack-lab'),
  labRun: () => request<LabRun>('/api/attack-lab/run', post()),
  labCompare: () => request<LabComparison>('/api/attack-lab/compare', post()),
  approvals: (filter: ApprovalFilter) => request<Approval[]>(`/api/approvals?status=${filter}`),
  decideApproval: (actionRequestId: number, decision: 'approve' | 'reject', comment: string) =>
    request<ApprovalDecisionResult>(
      '/api/approvals',
      json({ action_request_id: actionRequestId, decision, comment }),
    ),
}
