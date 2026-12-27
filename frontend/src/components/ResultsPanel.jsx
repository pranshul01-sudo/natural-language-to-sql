import { lazy, Suspense, useState } from 'react'
import { chooseChart } from '../lib/chooseChart'
import { downloadCsv } from '../lib/csv'
import ResultTable from './ResultTable'
import { Button, Notice, Panel } from './ui'

// The chart library is larger than the rest of the app, so it loads only when needed.
const ResultChart = lazy(() => import('./ResultChart'))

export default function ResultsPanel({ workspace }) {
  const { busy, error, result, runNumber } = workspace
  if (busy === 'execute') {
    return (
      <Panel title="Query results">
        <p role="status" className="mt-3 text-sm text-slate-600">
          Running the query…
        </p>
      </Panel>
    )
  }
  if (error?.step === 'execute') {
    return (
      <Panel title="Query results">
        <Notice tone="error">{error.message}</Notice>
      </Panel>
    )
  }
  // The key gives every run a fresh table: first page, original order.
  return result && <Results key={runNumber} result={result} workspace={workspace} />
}

function Results({ result, workspace }) {
  const [view, setView] = useState('table')
  const { columns, rows } = result
  const chart = chooseChart(columns, rows)
  const count = result.row_count.toLocaleString()

  return (
    <Panel
      title="Query results"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {chart && (
            <Button onClick={() => setView(view === 'table' ? 'chart' : 'table')}>
              {view === 'table' ? 'Show chart' : 'Show table'}
            </Button>
          )}
          <Button onClick={() => downloadCsv(columns, rows)} disabled={rows.length === 0}>
            Download CSV
          </Button>
        </div>
      }
    >
      <p role="status" className="mt-1 text-sm text-slate-500">
        {count} {result.row_count === 1 ? 'row' : 'rows'} in {Math.round(result.execution_ms)} ms
      </p>
      {!workspace.isResultCurrent && (
        <Notice tone="warning">
          The SQL has changed since this ran. These results belong to the earlier version.
        </Notice>
      )}
      {result.may_have_more_rows && (
        <Notice tone="warning">
          Only the first {count} rows were loaded, and there may be more. Sorting, the chart and the
          CSV cover only these rows.
        </Notice>
      )}
      {rows.length === 0 && <Notice>The query ran, but no rows matched.</Notice>}
      {rows.length > 0 && view === 'table' && <ResultTable columns={columns} rows={rows} />}
      {view === 'chart' && (
        <Suspense fallback={<p className="mt-4 text-sm text-slate-600">Loading the chart…</p>}>
          <ResultChart chart={chart} columns={columns} rows={rows} />
        </Suspense>
      )}
    </Panel>
  )
}
