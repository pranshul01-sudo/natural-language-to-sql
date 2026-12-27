import { toText } from './csv'

const INTEGER = /^-?\d+$/
const SPECIAL = { '-inf': -Infinity, inf: Infinity }

function compareNumbers(a, b) {
  // The API sends very large numbers as text. Only BigInt compares those exactly.
  if (INTEGER.test(a) && INTEGER.test(b)) {
    const [x, y] = [BigInt(a), BigInt(b)]
    return x < y ? -1 : x > y ? 1 : 0
  }
  const [x, y] = [SPECIAL[a] ?? Number(a), SPECIAL[b] ?? Number(b)]
  // PostgreSQL also puts NaN above every other number.
  if (Number.isNaN(x) || Number.isNaN(y)) return Number.isNaN(x) - Number.isNaN(y)
  return x < y ? -1 : x > y ? 1 : 0
}

const COMPARE = {
  number: compareNumbers,
  boolean: (a, b) => a - b,
  // PostgreSQL writes dates as 2025-01-31, so their text is already in the right order.
  date: (a, b) => (a < b ? -1 : a > b ? 1 : 0),
  text: (a, b) => toText(a).localeCompare(toText(b)),
}

/** Sort a copy of the rows by one column. Empty values always come last. */
export function sortRows(rows, column, kind, descending = false) {
  const compare = COMPARE[kind]
  return rows.toSorted((first, second) => {
    const [a, b] = [first[column], second[column]]
    if (a === null || b === null) return (a === null) - (b === null)
    return descending ? compare(b, a) : compare(a, b)
  })
}
