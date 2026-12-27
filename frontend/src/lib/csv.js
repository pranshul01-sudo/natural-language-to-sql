/** Text for a cell. Lists and objects become JSON, and an empty value becomes ''. */
export function toText(value) {
  if (value === null || value === undefined) return ''
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

function csvCell(value, kind) {
  let text = toText(value)
  // A spreadsheet would run text that starts like this as a formula. The quote stops it.
  if (kind !== 'number' && typeof value !== 'number' && /^[=+\-@\t\r]/.test(text)) {
    text = `'${text}`
  }
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export function toCsv(columns, rows) {
  const header = columns.map((column) => csvCell(column.name, 'text'))
  const body = rows.map((row) => row.map((value, i) => csvCell(value, columns[i].kind)))
  return [header, ...body].map((cells) => cells.join(',')).join('\r\n')
}

export function downloadCsv(columns, rows, filename = 'query-results.csv') {
  // Excel needs the byte order mark to read accents and other scripts correctly.
  const blob = new Blob(['\uFEFF', toCsv(columns, rows)], { type: 'text/csv;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
}
