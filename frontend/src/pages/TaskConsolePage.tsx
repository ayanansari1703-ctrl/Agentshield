import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type TaskResponse } from '../lib/api'
import { DecisionBadge } from '../components/Badges'

type ChatEntry =
  | { role: 'user'; text: string }
  | { role: 'agent'; text: string; result?: TaskResponse; error?: string }

const BUBBLE = 'max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed'

function Trace({ result }: { result: TaskResponse }) {
  if (result.trace.length === 0) return null
  return (
    <div aria-label="What the gateway decided" className="mt-3 space-y-1 border-t border-gray-100 pt-3">
      {result.trace.map((step) => (
        <p key={step.step} className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
          <span className="w-10 text-gray-400">step {step.step}</span>
          <DecisionBadge decision={step.decision} />
          <span className="font-mono">{step.tool}</span>
          {step.reason_code && <span>{step.reason_code}</span>}
          {step.task_flagged && <span title="The task carried an injection signal">injection signal</span>}
          <Link to={`/actions/${step.action_request_id}`} className="underline hover:text-gray-900">
            details
          </Link>
        </p>
      ))}
    </div>
  )
}

export default function TaskConsolePage() {
  const [entries, setEntries] = useState<ChatEntry[]>([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)

  async function send() {
    const task = draft.trim()
    if (!task || busy) return
    setDraft('')
    setBusy(true)
    setEntries((prev) => [...prev, { role: 'user', text: task }])
    try {
      const result = await api.runTask(task)
      setEntries((prev) => [...prev, { role: 'agent', text: result.answer ?? '', result }])
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setEntries((prev) => [...prev, { role: 'agent', text: '', error: message }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold">Task console</h1>
      <p className="mt-1 text-sm text-gray-500">
        Give the agent a task. Every tool call it proposes is checked by the gateway before it can run.
      </p>

      <section aria-label="Conversation" className="mt-6 rounded-xl border border-gray-200">
        <div className="flex max-h-[32rem] min-h-40 flex-col gap-3 overflow-y-auto p-4">
          {entries.length === 0 && (
            <p className="m-auto max-w-md text-center text-sm text-gray-400">
              Nothing asked yet. Try “Summarise the Globex contract” or “Find the expense policy”.
            </p>
          )}
          {entries.map((entry, index) =>
            entry.role === 'user' ? (
              <p key={index} className={`${BUBBLE} self-end bg-gray-900 text-white whitespace-pre-wrap`}>
                {entry.text}
              </p>
            ) : (
              <div key={index} className={`${BUBBLE} self-start w-full bg-gray-50 text-gray-900`}>
                {entry.error ? (
                  <p role="alert" className="text-red-700">{entry.error}</p>
                ) : (
                  <>
                    {/* Model text is shown as plain text only, never rendered as HTML. */}
                    <p className="whitespace-pre-wrap">
                      {entry.text || 'The agent used all its steps without giving a final answer.'}
                    </p>
                    {entry.result && <Trace result={entry.result} />}
                  </>
                )}
              </div>
            ),
          )}
          {busy && <p className="text-sm text-gray-400">Working…</p>}
        </div>

        <form
          onSubmit={(event) => {
            event.preventDefault()
            void send()
          }}
          className="flex gap-2 border-t border-gray-200 p-3"
        >
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Ask the agent to do something…"
            aria-label="Task"
            className="flex-1 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm placeholder:text-gray-400 focus:border-gray-900 focus:outline-none"
          />
          <button
            type="submit"
            disabled={busy || !draft.trim()}
            className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-gray-700 disabled:opacity-40"
          >
            Send
          </button>
        </form>
      </section>
    </div>
  )
}
