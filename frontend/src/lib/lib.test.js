import { describe, expect, it } from 'vitest'
import { axisNumber } from './axisNumber'
import { chooseChart, parseDate } from './chooseChart'
import { toCsv } from './csv'
import { sortRows } from './sortRows'

const col = (name, kind = 'text') => ({ name, kind })
const sorted = (values, kind, descending) =>
  sortRows(values.map((value) => [value]), 0, kind, descending).map(([value]) => value)

describe('toCsv', () => {
  it('quotes separators, quotes and line breaks', () => {
    const rows = [['a,b', 'say "hi"'], ['two\nlines', null]]
    expect(toCsv([col('x'), col('y')], rows)).toBe('x,y\r\n"a,b","say ""hi"""\r\n"two\nlines",')
  })

  it.each(['=1+1', '+1', '-1', '@SUM(A1)', '\tx'])('stops %j from running as a formula', (text) => {
    expect(toCsv([col('x')], [[text]])).toBe(`x\r\n'${text}`)
  })

  it('protects column names too, because a query can choose them', () => {
    expect(toCsv([col('=cmd')], [])).toBe("'=cmd")
  })

  it('leaves negative numbers alone, even large ones that arrive as text', () => {
    expect(toCsv([col('n', 'number')], [[-5.5], ['-9007199254740993']])).toBe(
      'n\r\n-5.5\r\n-9007199254740993',
    )
  })

  it('writes lists as JSON', () => {
    expect(toCsv([col('tags')], [[['a', 'b']]])).toBe('tags\r\n"[""a"",""b""]"')
  })
})

describe('sortRows', () => {
  it('sorts numbers by value and not as text', () => {
    expect(sorted([10, 9, -1, 2.5], 'number')).toEqual([-1, 2.5, 9, 10])
  })

  it('compares very large numbers exactly', () => {
    const values = ['9007199254740993', '9007199254740992', 5]
    expect(sorted(values, 'number')).toEqual([5, '9007199254740992', '9007199254740993'])
  })

  it('orders infinity and NaN like PostgreSQL', () => {
    expect(sorted(['NaN', 'inf', 1, '-inf'], 'number')).toEqual(['-inf', 1, 'inf', 'NaN'])
  })

  it('keeps empty values last in both directions', () => {
    expect(sorted([null, 1, 2], 'number')).toEqual([1, 2, null])
    expect(sorted([null, 1, 2], 'number', true)).toEqual([2, 1, null])
  })

  it('sorts dates, text and booleans', () => {
    expect(sorted(['2025-10-01', '2025-09-30'], 'date')).toEqual(['2025-09-30', '2025-10-01'])
    expect(sorted(['b', 'A', 'c'], 'text')).toEqual(['A', 'b', 'c'])
    expect(sorted([true, false], 'boolean')).toEqual([false, true])
  })

  it('does not change the original rows', () => {
    const rows = [[2], [1]]
    sortRows(rows, 0, 'number')
    expect(rows).toEqual([[2], [1]])
  })
})

describe('chooseChart', () => {
  const status = col('status')
  const orders = col('orders', 'number')

  it('draws categories as bars and dates as a line', () => {
    expect(chooseChart([status, orders], [['a', 1], ['b', 2]])).toEqual({
      type: 'bar', label: 0, measures: [1],
    })
    const months = [['2025-07-01 00:00:00+00', 1], ['2025-08-01 00:00:00+00', 2]]
    expect(chooseChart([col('month', 'date'), orders], months).type).toBe('line')
  })

  it('recognises dates that a query formatted as text', () => {
    expect(chooseChart([col('month'), orders], [['2025-07', 1], ['2025-08', 2]]).type).toBe('line')
  })

  it('accepts 1 January 1970, which is stored as zero', () => {
    const rows = [['1970-01-01', 1], ['1970-01-02', 2]]
    expect(chooseChart([col('day', 'date'), orders], rows).type).toBe('line')
  })

  it('never draws an ID or a calendar number', () => {
    const rows = [[1, 'a', 2025], [2, 'b', 2024]]
    expect(chooseChart([col('customer_id', 'number'), status, col('year', 'number')], rows)).toBeNull()
    const totals = [col('customer_id', 'number'), status, col('revenue_per_month', 'number')]
    expect(chooseChart(totals, rows).measures).toEqual([2])
  })

  it.each([
    ['one row', [status, orders], [['a', 1]]],
    ['no rows', [status, orders], []],
    ['repeated labels, which are not totals', [status, orders], [['a', 1], ['a', 2]]],
    ['a missing label', [status, orders], [['a', 1], [null, 2]]],
    ['two label columns', [status, col('city'), orders], [['a', 'x', 1], ['b', 'y', 2]]],
    ['no label column', [orders], [[1], [2]]],
    ['no numbers', [status], [['a'], ['b']]],
    ['numbers too large to draw', [status, orders], [['a', '9007199254740993'], ['b', 1]]],
    ['a date that is not a point in time', [col('d', 'date'), orders], [['infinity', 1], ['2025-01-01', 2]]],
    ['too many categories', [status, orders], Array.from({ length: 21 }, (_, i) => [`c${i}`, i])],
  ])('draws nothing for %s', (_, columns, rows) => {
    expect(chooseChart(columns, rows)).toBeNull()
  })
})

describe('parseDate', () => {
  it('keeps the time as written, whatever the time zone', () => {
    expect(parseDate('2025-07-01 13:30:00+05:30')).toBe(Date.UTC(2025, 6, 1, 13, 30))
    expect(parseDate('2025-07')).toBe(Date.UTC(2025, 6, 1))
    expect(parseDate('1 year 2 mons')).toBeNull()
  })
})

describe('axisNumber', () => {
  it.each([
    [0, 'en-US', '0'],
    [2500, 'en-US', '2,500'],
    [35_000, 'en-US', '35K'],
    [1_050_000, 'en-US', '1.05M'],
    [-12_500_000, 'en-US', '-12.5M'],
    [105_000, 'en-IN', '1.05L'],
  ])('shortens %d for %s without rounding it to another value', (value, locale, label) => {
    expect(axisNumber(value, locale)).toBe(label)
  })
})
