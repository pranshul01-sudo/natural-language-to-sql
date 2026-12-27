import { Button, Notice, Panel } from './ui'

const CHECK_LABELS = {
  valid: { text: 'Valid', style: 'bg-emerald-50 text-emerald-800' },
  rejected: { text: 'Rejected', style: 'bg-red-50 text-red-800' },
  unchecked: { text: 'Not checked', style: 'bg-amber-50 text-amber-800' },
}

export default function SqlPanel({ workspace }) {
  const { answer, busy, check, error, isChecked, sql } = workspace
  const state = !isChecked ? 'unchecked' : check.is_valid ? 'valid' : 'rejected'
  const isEmpty = sql.trim() === ''
  const label = CHECK_LABELS[state]

  return (
    <Panel
      title="Generated SQL"
      actions={
        !isEmpty && (
          <span role="status" className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${label.style}`}>
            {label.text}
          </span>
        )
      }
    >
      <textarea
        aria-label="SQL"
        spellCheck={false}
        rows={Math.min(16, Math.max(5, sql.split('\n').length + 1))}
        value={sql}
        // The reply will replace this text, so typing now would be lost.
        readOnly={busy === 'generate'}
        onChange={(event) => workspace.setSql(event.target.value)}
        placeholder="SQL appears here. You can edit it, or write your own."
        className="mt-3 w-full resize-y rounded-md border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm focus:outline-2 focus:outline-teal-700"
      />

      {state === 'rejected' && (
        <Notice tone="error">
          <p className="font-medium">This SQL will not be run:</p>
          <ul className="mt-1 list-disc pl-5">
            {check.issues.map((issue) => (
              <li key={issue.message}>{issue.message}</li>
            ))}
          </ul>
        </Notice>
      )}
      {error?.step === 'validate' && <Notice tone="error">{error.message}</Notice>}

      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        {answer && <AnswerDetails answer={answer} />}
        <Button onClick={workspace.validate} disabled={busy !== null || isEmpty}>
          {busy === 'validate' ? 'Validating…' : 'Validate'}
        </Button>
        <Button
          variant="primary"
          onClick={workspace.execute}
          disabled={busy !== null || isEmpty || state === 'rejected'}
        >
          {busy === 'execute' ? 'Running…' : 'Execute'}
        </Button>
      </div>
    </Panel>
  )
}

function AnswerDetails({ answer }) {
  const attempts = answer.failed_attempts
  return (
    <details className="mr-auto min-w-0 text-sm text-slate-600">
      <summary className="cursor-pointer focus-visible:outline-2 focus-visible:outline-teal-700">
        {attempts.length > 0
          ? `Corrected ${attempts.length === 1 ? 'once' : `${attempts.length} times`} · details`
          : 'Details'}
      </summary>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt className="text-slate-500">Tables shown to the model</dt>
        <dd>{answer.tables.map((table) => table.name).join(', ') || 'None'}</dd>
        <dt className="text-slate-500">Model</dt>
        <dd>{answer.model ?? 'Not called'}</dd>
        <dt className="text-slate-500">Model time</dt>
        <dd>{answer.llm_ms === null ? '–' : `${Math.round(answer.llm_ms)} ms`}</dd>
      </dl>
      {attempts.map((attempt, i) => (
        <div key={i} className="mt-3">
          <p className="text-slate-500">Refused draft {i + 1}</p>
          <pre className="mt-1 overflow-x-auto rounded bg-slate-50 p-2 font-mono text-xs">{attempt.sql}</pre>
          <p className="mt-1 text-red-800">{attempt.problems.join(' ')}</p>
        </div>
      ))}
    </details>
  )
}
