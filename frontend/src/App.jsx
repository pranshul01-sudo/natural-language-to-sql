import ConnectionStatus from './components/ConnectionStatus'
import ExplanationPanel from './components/ExplanationPanel'
import HistoryPanel from './components/HistoryPanel'
import QuestionForm from './components/QuestionForm'
import ResultsPanel from './components/ResultsPanel'
import SchemaPanel from './components/SchemaPanel'
import SqlPanel from './components/SqlPanel'
import { Notice } from './components/ui'
import { useConnection } from './hooks/useConnection'
import { useHistory } from './hooks/useHistory'
import { useWorkspace } from './hooks/useWorkspace'

export default function App() {
  const connection = useConnection()
  const history = useHistory()
  const workspace = useWorkspace({ onSaved: history.reload })
  const steps = workspace.isChecked ? workspace.check.explanation : []

  function reconnect() {
    connection.reconnect()
    history.reload()
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4">
          <div className="flex items-center gap-3">
            <img src="/favicon.svg" alt="" className="size-8" />
            <div>
              <h1 className="text-lg font-semibold">Natural Language to SQL</h1>
              <p className="text-sm text-slate-500">AI Database Query Assistant</p>
            </div>
          </div>
          <ConnectionStatus connection={connection} onReconnect={reconnect} />
        </div>
      </header>

      <main className="mx-auto grid max-w-7xl gap-5 px-4 py-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-5">
          {connection.status === 'offline' && <Notice tone="error">{connection.message}</Notice>}
          <QuestionForm workspace={workspace} schema={connection.schema} />
          <SqlPanel workspace={workspace} />
          {steps.length > 0 && <ExplanationPanel steps={steps} />}
          <ResultsPanel workspace={workspace} />
        </div>
        <aside className="min-w-0 space-y-5">
          <HistoryPanel
            history={history}
            onOpen={workspace.openEntry}
            onRun={workspace.runEntry}
            busy={workspace.busy !== null}
          />
          {connection.schema && <SchemaPanel schema={connection.schema} />}
        </aside>
      </main>
    </div>
  )
}
