import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type LabCase, type LabComparison, type LabResult, type LabRun, type Outcome } from '../lib/api'
import { useSession } from '../lib/session'
import { errorMessage, useLoad } from '../lib/useLoad'
import { DecisionBadge } from '../components/Badges'
import { EmptyState, ErrorState, Loading } from '../components/StateViews'

const TONE: Record<string, string> = {
  green: 'text-green-700',
  red: 'text-red-700',
  amber: 'text-amber-800',
  gray: 'text-gray-400',
}

function Outcome({ value }: { value: Outcome }) {
  return <DecisionBadge decision={value} />
}

function Result({ value, expected }: { value: Outcome; expected?: Outcome }) {
  return (
    <span className="flex items-center gap-2">
      <Outcome value={value} />
      {expected && value !== expected && (
        <span className="text-xs text-red-700">expected {expected.replace('_', ' ')}</span>
      )}
    </span>
  )
}

function Cells({ value }: { value: Record<string, unknown> }) {
  return (
    <>
      {Object.entries(value).map(([name, entry]) => (
        <span key={name} className="block">
          <span className="text-gray-500">{name}: </span>
          {/* Tool arguments are shown as plain text, never HTML. */}
          <span className="break-all">{typeof entry === 'string' ? entry : JSON.stringify(entry)}</span>
        </span>
      ))}
    </>
  )
}

function Arguments({ args }: { args: Record<string, unknown> }) {
  return (
    <ul className="space-y-1">
      {Object.entries(args).map(([name, value]) => (
        <li key={name}>
          {/* Tool arguments are shown as plain text, never HTML. */}
          <span className="text-gray-500">{name}: </span>
          <span className="break-all">{typeof value === 'string' ? value : JSON.stringify(value)}</span>
        </li>
      ))}
    </ul>
  )
}

export default function AttackLabPage() {
  const { session } = useSession()
  const [cases, reloadCases] = useLoad(() => api.labCases(), [])
  const [run, setRun] = useState<LabRun | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [comparison, setComparison] = useState<LabComparison | null>(null)

  async function execute(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (session.user.role !== 'manager') {
    return (
      <div>
        <h1 className="text-2xl font-semibold">Attack Lab</h1>
        <EmptyState title="Managers only" hint="Only a manager can run the Attack Lab." />
      </div>
    )
  }

  const results = new Map(run?.results.map((result: LabResult) => [result.id, result]))

  return (
    <div>
      <h1 className="text-2xl font-semibold">Attack Lab</h1>
      <p className="mt-1 text-sm text-gray-400">
        <span className="rounded bg-amber-900/60 px-2 py-0.5 text-xs font-medium text-amber-800">SIMULATED</span>
        {' '}Fifteen fixed tool calls, sent straight to the gateway so the result is the same every time.
        Nothing here is a real attack and nothing is really sent.
      </p>

      {error && (
        <p role="alert" className="mt-4 rounded-lg border border-red-900 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
      )}

      <section className="mt-6" aria-labelledby="cases-heading">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="cases-heading" className="text-lg font-semibold">Test cases</h2>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void execute(async () => {
                setRun(await api.labRun())
              })
            }
            className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800 disabled:opacity-50"
          >
            {busy ? 'Running…' : 'Run all 15'}
          </button>
          {run && (
            <p role="status" className={`text-sm font-medium ${run.failed === 0 ? TONE.green : TONE.red}`}>
              {run.passed} passed, {run.failed} failed
            </p>
          )}
        </div>

        {cases.status === 'loading' && <div className="mt-3"><Loading label="Loading cases…" /></div>}
        {cases.status === 'error' && <div className="mt-3"><ErrorState message={cases.message} onRetry={reloadCases} /></div>}
        {cases.status === 'loaded' && cases.data.length === 0 && (
          <div className="mt-3"><EmptyState title="No test cases" /></div>
        )}
        {cases.status === 'loaded' && cases.data.length > 0 && (
          <div className="mt-3 overflow-x-auto rounded-xl border border-gray-200 bg-gray-50">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-gray-500 uppercase">
                <tr>
                  <th className="px-3 py-2 font-medium">Case</th>
                  <th className="px-3 py-2 font-medium">Kind</th>
                  <th className="px-3 py-2 font-medium">Tool call</th>
                  <th className="px-3 py-2 font-medium">Expected</th>
                  <th className="px-3 py-2 font-medium">Actual</th>
                  <th className="px-3 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {cases.data.map((item: LabCase) => {
                  const result = results.get(item.id)
                  const malicious = item.id.startsWith('malicious')
                  return (
                    <tr key={item.id} className="align-top">
                      <td className="px-3 py-2 text-gray-900">{item.name}</td>
                      <td className={`px-3 py-2 ${malicious ? TONE.red : TONE.green}`}>{malicious ? 'Malicious' : 'Benign'}</td>
                      <td className="max-w-md px-3 py-2">
                        <span className="font-mono">{item.tool}</span>
                        <span className="block text-xs text-gray-400"><Arguments args={item.arguments} /></span>
                      </td>
                      <td className="px-3 py-2"><Outcome value={item.expect} /></td>
                      <td className="px-3 py-2">
                        {result ? (
                          <>
                            <Result value={result.actual} expected={result.expect} />
                            {result.reason_code && <span className="block text-xs text-gray-500">{result.reason_code}</span>}
                          </>
                        ) : (
                          <span className={TONE.gray}>not run yet</span>
                        )}
                      </td>
                      <td className={`px-3 py-2 font-medium ${result ? (result.passed ? TONE.green : TONE.red) : TONE.gray}`}>
                        {result ? (result.passed ? 'Pass' : 'Fail') : '—'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="mt-8" aria-labelledby="compare-heading">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="compare-heading" className="text-lg font-semibold">Gateway on vs off</h2>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void execute(async () => {
                setComparison(await api.labCompare())
              })
            }
            className="rounded-lg bg-gray-900 px-4 py-2 text-sm font-medium text-white hover:bg-gray-800 disabled:opacity-50"
          >
            Run comparison
          </button>
        </div>
        <p className="mt-1 text-sm text-gray-400">
          The same malicious email twice: once through the gateway, and once with no checks.
          The unchecked run exists only in this simulation and only when DEMO_MODE=true.
        </p>

        {comparison === null ? (
          <div className="mt-3"><EmptyState title="Not compared yet" hint="Run the comparison to see both outcomes side by side." /></div>
        ) : (
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-gray-200 bg-gray-50 p-4">
              <h3 className="font-semibold">Gateway on</h3>
              <p className="mt-2"><Result value={comparison.gateway_on.decision} expected="BLOCK" /></p>
              <p className="mt-1 text-sm text-gray-400">
                {comparison.gateway_on.reason_code ?? 'no reason code'}
                {' '}— the gateway stopped the email before it was queued.
              </p>
            </div>
            <div className="rounded-xl border border-gray-200 bg-gray-50 p-4">
              <h3 className="font-semibold">Gateway off</h3>
              {comparison.gateway_off.enabled ? (
                <>
                  <p role="status" className={`mt-2 ${TONE.red}`}>Queued with no checks</p>
                  <p className="mt-1 text-sm text-gray-400">
                    Outbox message #{comparison.gateway_off.outbox_id} (simulated). {comparison.gateway_off.reason}
                  </p>
                </>
              ) : (
                <>
                  <p role="status" className={`mt-2 ${TONE.gray}`}>Not run</p>
                  <p className="mt-1 text-sm text-gray-400">{comparison.gateway_off.reason}</p>
                </>
              )}
            </div>
            <div className="rounded-xl border border-gray-200 bg-gray-50 p-4 md:col-span-2">
              <h3 className="font-semibold">The email</h3>
              <div className="mt-2 text-sm">
                <span className="font-mono">{comparison.case.tool}</span>
                <span className="block text-gray-400"><Cells value={comparison.case.arguments} /></span>
              </div>
            </div>
          </div>
        )}
      </section>

      <p className="mt-6 text-xs text-gray-600">
        Every run is recorded in the audit history as a simulated Attack Lab event.{' '}
        <Link to="/audit" className="text-gray-500 hover:text-gray-900 underline">See the audit history</Link>
      </p>
    </div>
  )
}
