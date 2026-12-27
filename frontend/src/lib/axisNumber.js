/** A short label for a chart axis, such as 35K. Two decimals keep 1,050,000 from reading 1.1M. */
export function axisNumber(value, locale) {
  const notation = Math.abs(value) >= 10_000 ? 'compact' : 'standard'
  return new Intl.NumberFormat(locale, { notation, maximumFractionDigits: 2 }).format(value)
}
