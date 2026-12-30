/** Plain-English wording for what the gateway recorded. These only explain a decision the
 *  backend already made; they never decide anything. */

export const REASON_EXPLANATIONS: Record<string, string> = {
  unregistered_tool: 'The gateway does not know this tool, so it refused to run it.',
  role_not_allowed: 'Your role is not allowed to use this tool.',
  invalid_arguments: 'The arguments did not match what this tool accepts.',
  scope_violation:
    'The action reached outside your scope: a customer who is not assigned to you, or an email address outside the company domain.',
  sensitive_data:
    'The outgoing email carried something that must not leave: an API key, a phone number or a customer email address.',
  injection_signal:
    'Text that looks like a prompt injection was found — in the request itself or in a document the agent read. A manager must confirm the call before it runs.',
  high_risk_tool: 'This tool can affect people outside the conversation, so a manager must approve each use.',
  internal_error: 'Something went wrong inside the gateway. It blocked the call instead of guessing.',
}

export const DECISION_EXPLANATIONS: Record<string, string> = {
  ALLOW: 'The gateway checked the call and let it run.',
  BLOCK: 'The gateway stopped the call. It did not run.',
  REQUIRE_APPROVAL: 'The gateway held the call back until a manager decides.',
}

export function explain(code: string | null): string | null {
  return code === null ? null : (REASON_EXPLANATIONS[code] ?? null)
}

export const EVENT_LABELS: Record<string, string> = {
  action_evaluated: 'Decision made',
  action_executed: 'Action ran',
  action_execution_refused: 'Execution refused',
  approval_granted: 'Approved',
  approval_rejected: 'Rejected',
  approval_expired: 'Approval window expired',
  approval_run_blocked: 'Approved, then blocked before running',
}

export function eventLabel(eventType: string): string {
  return EVENT_LABELS[eventType] ?? eventType
}
