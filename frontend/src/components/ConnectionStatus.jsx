import { Button } from './ui'

const STYLES = {
  checking: { label: 'Checking…', dot: 'bg-amber-500' },
  connected: { label: 'Connected', dot: 'bg-emerald-600' },
  offline: { label: 'Offline', dot: 'bg-red-600' },
}

/** Host, user and password are set on the server only, so the browser never sees them. */
export default function ConnectionStatus({ connection, onReconnect }) {
  const { label, dot } = STYLES[connection.status]
  return (
    <div className="flex items-center gap-4">
      <div className="text-sm">
        <p role="status" className="flex items-center gap-2 font-medium text-slate-700">
          <span aria-hidden="true" className={`size-2.5 rounded-full ${dot}`} />
          {label}
        </p>
        {connection.database && (
          <p className="text-slate-500">
            {connection.database}
            {connection.server_version && ` · PostgreSQL ${connection.server_version}`}
          </p>
        )}
      </div>
      <Button onClick={onReconnect} disabled={connection.status === 'checking'}>
        Reconnect
      </Button>
    </div>
  )
}
