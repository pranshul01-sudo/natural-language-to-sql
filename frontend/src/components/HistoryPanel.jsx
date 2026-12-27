import { Button, Notice, Panel } from './ui'

const STATUS = {
  succeeded: { label: 'Succeeded', style: 'text-emerald-700' },
  failed: { label: 'Failed', style: 'text-red-700' },
  rejected: { label: 'Rejected', style: 'text-red-700' },
  not_run: { label: 'Not run', style: 'text-slate-500' },
  unanswered: { label: 'No SQL', style: 'text-amber-700' },
}
const TIME = { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }

export default function HistoryPanel({ history, onOpen, onRun, busy }) {
  const { entries, error, nextBeforeId } = history
  return (
    <Panel title="Query history">
      {error && <Notice tone="error">{error}</Notice>}
      {entries === null && !error && <p className="mt-3 text-sm text-slate-500">Loading…</p>}
      {entries?.length === 0 && (
        <p className="mt-3 text-sm text-slate-500">Questions you ask will appear here.</p>
      )}
      {entries?.length > 0 && (
        <ul className="mt-2 divide-y divide-slate-100">
          {entries.map((entry) => (
            <HistoryItem key={entry.id} entry={entry} onOpen={onOpen} onRun={onRun} busy={busy} />
          ))}
        </ul>
      )}
      {nextBeforeId && (
        <Button onClick={history.loadMore} className="mt-2 w-full">
          Show older queries
        </Button>
      )}
    </Panel>
  )
}

function HistoryItem({ entry, onOpen, onRun, busy }) {
  const status = STATUS[entry.status]
  const sql = entry.submitted_sql ?? entry.generated_sql
  const title = entry.question ?? sql
  const canRun = sql && entry.status !== 'rejected'
  return (
    <li className="flex items-start gap-2 py-2">
      <button
        type="button"
        onClick={() => onOpen(entry)}
        className="min-w-0 flex-1 rounded text-left hover:text-teal-800 focus-visible:outline-2 focus-visible:outline-teal-700"
      >
        <span className={`line-clamp-2 text-sm wrap-anywhere ${entry.question ? '' : 'font-mono'}`}>{title}</span>
        <span className="mt-0.5 block text-xs text-slate-500">
          <span className={`font-medium ${status.style}`}>{status.label}</span>
          {entry.row_count !== null && ` · ${entry.row_count} ${entry.row_count === 1 ? 'row' : 'rows'}`}
          {entry.execution_ms !== null && ` · ${Math.round(entry.execution_ms)} ms`}
          {' · '}
          <time dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString(undefined, TIME)}</time>
        </span>
      </button>
      {canRun && (
        <Button onClick={() => onRun(entry)} disabled={busy} aria-label={`Run again: ${title}`} className="px-2.5 py-1 text-xs">
          Run
        </Button>
      )}
    </li>
  )
}
