import { describe, expect, it } from 'vitest'
import { escapeCsvCell } from './csvExport'

describe('escapeCsvCell', () => {
  it('passes plain text and numbers through', () => {
    expect(escapeCsvCell('Acme')).toBe('Acme')
    expect(escapeCsvCell(42)).toBe('42')
    expect(escapeCsvCell(true)).toBe('true')
  })

  it('renders null and undefined as empty cells', () => {
    expect(escapeCsvCell(null)).toBe('')
    expect(escapeCsvCell(undefined)).toBe('')
  })

  it.each(['=1+1', '+SUM(A1)', '-2+3', '@cmd', '\tx', '\rx'])(
    'neutralises a formula-leading string %j with an apostrophe',
    (value) => {
      const out = escapeCsvCell(value)
      const unquoted = out.startsWith('"') ? out.slice(1, -1) : out
      expect(unquoted.startsWith("'")).toBe(true)
    },
  )

  it('keeps negative numbers numeric (no apostrophe)', () => {
    expect(escapeCsvCell(-5)).toBe('-5')
    expect(escapeCsvCell(-0.25)).toBe('-0.25')
  })

  it('quotes and still neutralises a formula containing a comma or quote', () => {
    expect(escapeCsvCell('=HYPERLINK("http://x","y")')).toBe(
      `"'=HYPERLINK(""http://x"",""y"")"`,
    )
  })

  it('quotes values with a comma, newline, quote or bare carriage return', () => {
    expect(escapeCsvCell('a,b')).toBe('"a,b"')
    expect(escapeCsvCell('a\nb')).toBe('"a\nb"')
    expect(escapeCsvCell('say "hi"')).toBe('"say ""hi"""')
    expect(escapeCsvCell('a\rb')).toBe('"a\rb"')
  })
})
