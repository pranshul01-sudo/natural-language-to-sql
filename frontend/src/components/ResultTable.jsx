import { useState } from 'react'
import { toText } from '../lib/csv'
import { sortRows } from '../lib/sortRows'
import { Button } from './ui'

const PAGE_SIZE = 25

export default function ResultTable({ columns, rows }) {
  // Null keeps the order that the query asked for.
  const [sort, setSort] = useState(null)
  const [page, setPage] = useState(0)

  const sorted = sort
    ? sortRows(rows, sort.column, columns[sort.column].kind, sort.descending)
    : rows
  const pages = Math.ceil(rows.length / PAGE_SIZE)
  const start = page * PAGE_SIZE
  const visible = sorted.slice(start, start + PAGE_SIZE)

  /** Ascending, then descending, then back to the query's own order. */
  function sortBy(column) {
    setPage(0)
    if (sort?.column !== column) setSort({ column, descending: false })
    else setSort(sort.descending ? null : { column, descending: true })
  }

  return (
    <>
      <div
        role="region"
        aria-label="Result table"
        tabIndex={0}
        className="mt-3 overflow-x-auto rounded-md border border-slate-200 focus-visible:outline-2 focus-visible:outline-teal-700"
      >
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              {columns.map((column, i) => (
                <HeaderCell
                  key={i}
                  column={column}
                  direction={sort?.column === i ? (sort.descending ? 'descending' : 'ascending') : 'none'}
                  onSort={() => sortBy(i)}
                />
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {visible.map((row, i) => (
              <tr key={start + i} className="hover:bg-slate-50">
                {row.map((value, j) => (
                  <Cell key={j} value={value} kind={columns[j].kind} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {pages > 1 && (
        <nav aria-label="Result pages" className="mt-3 flex items-center justify-between gap-3 text-sm text-slate-600">
          <span>
            Rows {start + 1}–{start + visible.length} of {rows.length}
          </span>
          <span className="flex gap-2">
            <Button onClick={() => setPage(page - 1)} disabled={page === 0}>
              Previous
            </Button>
            <Button onClick={() => setPage(page + 1)} disabled={page === pages - 1}>
              Next
            </Button>
          </span>
        </nav>
      )}
    </>
  )
}

const ARROWS = { none: '↕', ascending: '↑', descending: '↓' }

function HeaderCell({ column, direction, onSort }) {
  return (
    <th scope="col" aria-sort={direction} className={`p-0 font-medium ${alignment(column.kind)}`}>
      <button
        type="button"
        onClick={onSort}
        className={`w-full px-3 py-2 whitespace-nowrap hover:text-slate-900 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-teal-700 ${alignment(column.kind)}`}
      >
        {column.name}
        <span aria-hidden="true" className={`ml-1 ${direction === 'none' ? 'text-slate-300' : ''}`}>
          {ARROWS[direction]}
        </span>
      </button>
    </th>
  )
}

function Cell({ value, kind }) {
  if (value === null) return <td className={`px-3 py-2 text-slate-400 italic ${alignment(kind)}`}>null</td>
  const text = toText(value)
  return (
    <td
      title={text.length > 40 ? text : undefined}
      className={`max-w-80 truncate px-3 py-2 ${alignment(kind)}`}
    >
      {text}
    </td>
  )
}

const alignment = (kind) => (kind === 'number' ? 'text-right tabular-nums' : 'text-left')
