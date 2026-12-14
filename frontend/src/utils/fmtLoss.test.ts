import { describe, expect, it } from 'vitest'
import { fmtLoss } from './fmtLoss'

describe('fmtLoss', () => {
  it.each([
    [undefined, '—'],
    [999, '$999'],
    [1_000, '$1k'],
    [999_499, '$999k'],
    [999_500, '$1.0M'],
    [1_500_000, '$1.5M'],
    [999_949_999, '$999.9M'],
    [999_950_000, '$1.0B'],
    [12_500_000_000, '$12.5B'],
  ])('formats %s as %s', (value, expected) => {
    expect(fmtLoss(value)).toBe(expected)
  })
})
