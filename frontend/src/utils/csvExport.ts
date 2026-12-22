type CsvValue = string | number | boolean | null | undefined

// A spreadsheet treats a text cell starting with one of these as a formula
// (CSV/formula injection, OWASP). Strings only: real numbers like -5 stay numeric.
const FORMULA_LEADING = /^[=+\-@\t\r]/

/**
 * Escapes one CSV cell: neutralises formula-leading text with an apostrophe,
 * then quotes the value if it contains a comma, quote, newline or carriage return.
 */
export function escapeCsvCell(v: CsvValue): string {
  let s = v === null || v === undefined ? '' : String(v)
  if (typeof v === 'string' && FORMULA_LEADING.test(s)) {
    s = `'${s}`
  }
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`
  }
  return s
}

/**
 * Triggers a browser download of a CSV file built from `rows`.
 * Each row is an array of values in the same order as `headers`.
 */
export function downloadCsv(
  filename: string,
  headers: string[],
  rows: CsvValue[][],
): void {
  const lines = [
    headers.map(escapeCsvCell).join(','),
    ...rows.map(row => row.map(escapeCsvCell).join(',')),
  ]

  const blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
