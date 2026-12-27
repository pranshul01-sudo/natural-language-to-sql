import { useBackendHealth } from '../hooks/useBackendHealth'

const STATUS_STYLES = {
  checking: { label: 'Checking…', dot: 'bg-amber-500' },
  online: { label: 'Online', dot: 'bg-emerald-600' },
  offline: { label: 'Offline', dot: 'bg-red-600' },
}

export default function BackendStatus() {
  const { status, health, retry } = useBackendHealth()
  const { label, dot } = STATUS_STYLES[status]

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="font-semibold text-slate-900">Backend API</h2>
        <p role="status" className="flex items-center gap-2 text-sm font-medium text-slate-700">
          <span aria-hidden="true" className={`size-2.5 rounded-full ${dot}`} />
          {label}
        </p>
      </div>

      {status === 'online' && (
        <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-slate-500">Version</dt>
          <dd className="font-mono text-slate-900">{health.version}</dd>
          <dt className="text-slate-500">Environment</dt>
          <dd className="font-mono text-slate-900">{health.environment}</dd>
        </dl>
      )}

      {status === 'offline' && (
        <div className="mt-4 text-sm text-slate-600">
          <p>The API did not respond. Start it on port 8000, then try again.</p>
          <button
            type="button"
            onClick={retry}
            className="mt-3 rounded-md bg-teal-700 px-3 py-1.5 font-medium text-white hover:bg-teal-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700"
          >
            Try again
          </button>
        </div>
      )}
    </section>
  )
}
