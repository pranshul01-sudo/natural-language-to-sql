/** Small building blocks that keep spacing, colors and focus styles the same everywhere. */

const BUTTON =
  'inline-flex items-center justify-center rounded-md px-3.5 py-2 text-sm font-medium ' +
  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700 ' +
  'disabled:cursor-not-allowed disabled:opacity-50'
const BUTTON_STYLES = {
  primary: 'bg-teal-700 text-white enabled:hover:bg-teal-800',
  secondary: 'border border-slate-300 bg-white text-slate-700 enabled:hover:bg-slate-50',
}

export function Button({ variant = 'secondary', className = '', ...props }) {
  return (
    <button type="button" className={`${BUTTON} ${BUTTON_STYLES[variant]} ${className}`} {...props} />
  )
}

export function Panel({ title, actions, children }) {
  return (
    <section aria-label={title} className="min-w-0 rounded-lg border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="font-semibold text-slate-900">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  )
}

const NOTICE_STYLES = {
  error: 'border-red-200 bg-red-50 text-red-900',
  warning: 'border-amber-200 bg-amber-50 text-amber-900',
  info: 'border-slate-200 bg-slate-50 text-slate-700',
}

export function Notice({ tone = 'info', children }) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`mt-3 rounded-md border px-3 py-2 text-sm wrap-anywhere ${NOTICE_STYLES[tone]}`}
    >
      {children}
    </div>
  )
}
