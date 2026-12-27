const MAX_BARS = 20
const DATE = /^(\d{4})-(\d{2})(?:-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?)?/
const WHOLE_DATE = /^\d{4}-\d{2}(-\d{2})?$/
// Numbers that name something instead of measuring it. A bar for an ID means nothing.
const NOT_A_MEASURE = /(^|_)id$|^(year|quarter|month|week|day)$/i

/** The moment a date describes, as written: the time zone is ignored on purpose. */
export function parseDate(text) {
  const parts = DATE.exec(text)
  if (!parts) return null
  const [, year, month, day = 1, hour = 0, minute = 0, second = 0] = parts
  return Date.UTC(year, month - 1, day, hour, minute, second)
}

/**
 * Pick a chart that suits a result, or return null if none would be honest.
 *
 * Dates become a line and categories become bars. There must be one label column whose
 * values are all different: a repeated label means the rows are not totals, and a chart
 * would hide that.
 */
export function chooseChart(columns, rows) {
  if (rows.length < 2) return null
  const labels = columns.flatMap((column, i) => (column.kind === 'number' ? [] : [i]))
  if (labels.length !== 1) return null
  const [label] = labels

  const values = rows.map((row) => row[label])
  if (values.includes(null) || new Set(values.map(String)).size !== rows.length) return null

  const measures = columns.flatMap((column, i) =>
    column.kind === 'number' && !NOT_A_MEASURE.test(column.name) && isPlottable(rows, i) ? [i] : [],
  )
  if (measures.length === 0) return null

  const isTime =
    columns[label].kind === 'date' ||
    (columns[label].kind === 'text' && values.every((value) => WHOLE_DATE.test(value)))
  if (isTime) {
    const allDates = values.every((value) => parseDate(value) !== null)
    return allDates ? { type: 'line', label, measures } : null
  }
  return rows.length <= MAX_BARS ? { type: 'bar', label, measures } : null
}

/** Very large numbers and NaN arrive as text, and cannot be drawn exactly. */
function isPlottable(rows, column) {
  const values = rows.map((row) => row[column]).filter((value) => value !== null)
  return values.length >= 2 && values.every((value) => typeof value === 'number')
}
