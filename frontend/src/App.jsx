import BackendStatus from './components/BackendStatus'

export default function App() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl items-center gap-3 px-4 py-4">
          <img src="/favicon.svg" alt="" className="size-8" />
          <div>
            <h1 className="text-lg font-semibold">Natural Language to SQL</h1>
            <p className="text-sm text-slate-500">AI Database Query Assistant</p>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-8">
        <BackendStatus />
      </main>
    </div>
  )
}
