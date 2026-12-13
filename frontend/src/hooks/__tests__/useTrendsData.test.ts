import { renderHook, waitFor, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'

const fetchTemporalTrends = vi.fn()
const fetchAttackTypeOptions = vi.fn()
vi.mock('../../api/tabsApi', () => ({
  fetchTemporalTrends: (...a: unknown[]) => fetchTemporalTrends(...a),
  fetchAttackTypeOptions: (...a: unknown[]) => fetchAttackTypeOptions(...a),
}))

import { useTrendsData } from '../useTrendsData'

const trendA = [{ year: 2022, complaint_count: 10, total_loss: 1000, avg_loss_per_incident: 100 }]
const trendB = [{ year: 2023, complaint_count: 20, total_loss: 4000, avg_loss_per_incident: 200 }]

function response(items: typeof trendA) {
  return { items, attack_type: null, sector: null }
}

beforeEach(() => {
  fetchTemporalTrends.mockReset()
  fetchAttackTypeOptions.mockReset()
  fetchAttackTypeOptions.mockResolvedValue({ attack_types: ['Phishing', 'Ransomware'] })
  fetchTemporalTrends.mockResolvedValue(response(trendA))
})

describe('useTrendsData', () => {
  it('loads attack type options once and trends into data.trends', async () => {
    const { result, rerender } = renderHook(() => useTrendsData())
    expect(result.current.loading).toBe(true)

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data.trends).toEqual(trendA)
    expect(result.current.data.attackTypeOptions).toEqual(['Phishing', 'Ransomware'])
    expect(result.current.errors).toEqual([])
    expect(fetchTemporalTrends).toHaveBeenCalledTimes(1)
    expect(fetchTemporalTrends.mock.calls[0].slice(1)).toEqual([undefined, undefined, undefined, undefined])

    // Changing a filter refetches trends but must not reload the options.
    act(() => result.current.setSector('Education'))
    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(result.current.loading).toBe(false))
    rerender()
    expect(fetchAttackTypeOptions).toHaveBeenCalledTimes(1)
  })

  it('swallows a failed attack type options fetch and still loads trends with no errors', async () => {
    fetchAttackTypeOptions.mockRejectedValue(new Error('options down'))
    const { result } = renderHook(() => useTrendsData())

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data.attackTypeOptions).toEqual([])
    expect(result.current.data.trends).toEqual(trendA)
    expect(result.current.errors).toEqual([])
  })

  it('falls back to empty options when the response has no attack_types', async () => {
    fetchAttackTypeOptions.mockResolvedValue({})
    const { result } = renderHook(() => useTrendsData())

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data.attackTypeOptions).toEqual([])
  })

  it.each([
    ['setAttackType', 'Phishing', ['Phishing', undefined, undefined, undefined], 'selectedAttackType'],
    ['setSector', 'Education', [undefined, 'Education', undefined, undefined], 'selectedSector'],
    ['setYearFrom', 2020, [undefined, undefined, 2020, undefined], 'yearFrom'],
    ['setYearTo', 2023, [undefined, undefined, undefined, 2023], 'yearTo'],
  ] as const)('%s refetches with the new value in argument order', async (setter, value, expectedArgs, field) => {
    const { result } = renderHook(() => useTrendsData())
    await waitFor(() => expect(result.current.loading).toBe(false))
    fetchTemporalTrends.mockResolvedValue(response(trendB))

    act(() => {
      ;(result.current[setter] as (v: string | number) => void)(value)
    })

    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(2))
    const call = fetchTemporalTrends.mock.calls[1]
    expect(call[0]).toBeInstanceOf(AbortSignal)
    expect(call.slice(1)).toEqual(expectedArgs)
    await waitFor(() => expect(result.current.data.trends).toEqual(trendB))
    expect(result.current.data[field]).toBe(value)
  })

  it('clears trends and reports "Trends: <message>" when the trends fetch rejects', async () => {
    const { result } = renderHook(() => useTrendsData())
    await waitFor(() => expect(result.current.data.trends).toEqual(trendA))

    fetchTemporalTrends.mockRejectedValue(new Error('boom'))
    act(() => result.current.refresh())

    await waitFor(() => expect(result.current.errors).toEqual(['Trends: boom']))
    expect(result.current.data.trends).toEqual([])
    expect(result.current.loading).toBe(false)
  })

  it('stringifies a non-Error rejection into the error message', async () => {
    fetchTemporalTrends.mockRejectedValue('plain failure')
    const { result } = renderHook(() => useTrendsData())

    await waitFor(() => expect(result.current.errors).toEqual(['Trends: plain failure']))
    expect(result.current.data.trends).toEqual([])
  })

  it('on an AbortError rejection adds no error and keeps the existing trends', async () => {
    const { result } = renderHook(() => useTrendsData())
    await waitFor(() => expect(result.current.data.trends).toEqual(trendA))

    const abortError = new Error('The operation was aborted')
    abortError.name = 'AbortError'
    let rejectTrends: (e: unknown) => void = () => {}
    fetchTemporalTrends.mockReturnValue(new Promise((_, reject) => { rejectTrends = reject }))

    act(() => result.current.refresh())
    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(2))
    expect(result.current.loading).toBe(true)

    // Reject, then let all pending promise callbacks run (macrotask flush).
    await act(async () => {
      rejectTrends(abortError)
      await new Promise(resolve => setTimeout(resolve, 0))
    })

    expect(result.current.errors).toEqual([])
    // A real failure would have cleared trends; an abort must leave them untouched.
    expect(result.current.data.trends).toEqual(trendA)
  })

  it('aborts the in-flight request signal when a filter change supersedes it', async () => {
    let firstSignal: AbortSignal | undefined
    fetchTemporalTrends.mockImplementationOnce((signal: AbortSignal) => {
      firstSignal = signal
      return new Promise(() => {})
    })
    const { result } = renderHook(() => useTrendsData())
    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(1))
    expect(firstSignal?.aborted).toBe(false)

    act(() => result.current.setAttackType('Phishing'))

    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(2))
    expect(firstSignal?.aborted).toBe(true)
  })

  it('calls the setOnProgress callback with "Trends data" on success only', async () => {
    const onProgress = vi.fn()
    fetchTemporalTrends.mockRejectedValueOnce(new Error('first fails'))
    const { result } = renderHook(() => useTrendsData())
    act(() => result.current.setOnProgress?.(onProgress))

    await waitFor(() => expect(result.current.errors).toEqual(['Trends: first fails']))
    expect(onProgress).not.toHaveBeenCalled()

    act(() => result.current.refresh())
    await waitFor(() => expect(onProgress).toHaveBeenCalledWith('Trends data'))
    expect(onProgress).toHaveBeenCalledTimes(1)
    expect(result.current.data.trends).toEqual(trendA)
  })

  it('refresh() refetches with the current filters', async () => {
    const { result } = renderHook(() => useTrendsData())
    await waitFor(() => expect(result.current.loading).toBe(false))
    act(() => result.current.setAttackType('Ransomware'))
    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(result.current.loading).toBe(false))

    fetchTemporalTrends.mockResolvedValue(response(trendB))
    act(() => result.current.refresh())

    await waitFor(() => expect(fetchTemporalTrends).toHaveBeenCalledTimes(3))
    expect(fetchTemporalTrends.mock.calls[2].slice(1)).toEqual(['Ransomware', undefined, undefined, undefined])
    await waitFor(() => expect(result.current.data.trends).toEqual(trendB))
    expect(fetchAttackTypeOptions).toHaveBeenCalledTimes(1)
  })
})
