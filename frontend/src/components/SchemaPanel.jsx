import { Panel } from './ui'

/** What the application can see, so users know what they can ask about. */
export default function SchemaPanel({ schema }) {
  return (
    <Panel title="Tables">
      {schema.tables.length === 0 && (
        <p className="mt-3 text-sm text-slate-500">This database has no readable tables.</p>
      )}
      <ul className="mt-2 divide-y divide-slate-100 text-sm">
        {schema.tables.map((table) => (
          <li key={`${table.schema_name}.${table.name}`} className="py-2">
            <details>
              <summary className="cursor-pointer wrap-anywhere focus-visible:outline-2 focus-visible:outline-teal-700">
                {table.name} <span className="text-slate-500">({table.columns.length})</span>
              </summary>
              <ul className="mt-2 space-y-1 pl-4">
                {table.columns.map((column) => (
                  <Column key={column.name} column={column} table={table} />
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Column({ column, table }) {
  const link = table.foreign_keys.find((key) => key.columns.includes(column.name))
  return (
    <li className="wrap-anywhere">
      {column.name} <span className="text-xs text-slate-500">{column.data_type}</span>
      {table.primary_key.includes(column.name) && <span className="text-xs text-teal-800"> primary key</span>}
      {link && <span className="text-xs text-teal-800"> → {link.referred_table}</span>}
    </li>
  )
}
