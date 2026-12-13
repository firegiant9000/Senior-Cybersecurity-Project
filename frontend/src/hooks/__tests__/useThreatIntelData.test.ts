import { renderHook, waitFor, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'

const fetchNvdTimeline = vi.fn()
const fetchRecentKev = vi.fn()
const fetchRecentNvdCves = vi.fn()
vi.mock('../../api/tabsApi', () => ({
  fetchNvdTimeline: (...a: unknown[]) => fetchNvdTimeline(...a),
  fetchRecentKev: (...a: unknown[]) => fetchRecentKev(...a),
  fetchRecentNvdCves: (...a: unknown[]) => fetchRecentNvdCves(...a),
}))

const fetchSeverityDistribution = vi.fn()
vi.mock('../../api/dashboardSummary', () => ({
  fetchSeverityDistribution: (...a: unknown[]) => fetchSeverityDistribution(...a),
}))

import { useThreatIntelData } from '../useThreatIntelData'

const timeline = [{ month: '2026-01', count: 10 }]
const severity = [{ severity: 'HIGH', count: 3 }]
const kev = [{ cveId: 'CVE-2026-0001' }]
const cves = [{ cveId: 'CVE-2026-0002' }]

function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function mockAllSuccess() {
  fetchNvdTimeline.mockResolvedValue({ items: timeline })
  fetchSeverityDistribution.mockResolvedValue({ items: severity })
  fetchRecentKev.mockResolvedValue({ items: kev })
  fetchRecentNvdCves.mockResolvedValue({ items: cves })
}

describe('useThreatIntelData', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockAllSuccess()
  })

  it('fills all four fields with no errors when every fetch succeeds', async () => {
    const { result } = renderHook(() => useThreatIntelData())
    expect(result.current.loading).toBe(true)

    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(result.current.data).toEqual({
      nvdTimeline: timeline,
      severityDistribution: severity,
      recentKev: kev,
      recentCves: cves,
    })
    expect(result.current.errors).toEqual([])
  })

  it('requests KEV with page size 50 and recent CVEs with 20, passing a signal', async () => {
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(fetchRecentKev).toHaveBeenCalledWith(expect.any(AbortSignal), 50)
    expect(fetchRecentNvdCves).toHaveBeenCalledWith(expect.any(AbortSignal), 20)
    expect(fetchNvdTimeline).toHaveBeenCalledWith(expect.any(AbortSignal))
    expect(fetchSeverityDistribution).toHaveBeenCalledWith(expect.any(AbortSignal))
  })

  it('degrades to an empty list for one failed feed, keeps the rest, and reports a labelled error', async () => {
    fetchRecentKev.mockRejectedValue(new Error('boom'))
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(result.current.data.recentKev).toEqual([])
    expect(result.current.data.nvdTimeline).toEqual(timeline)
    expect(result.current.data.severityDistribution).toEqual(severity)
    expect(result.current.data.recentCves).toEqual(cves)
    expect(result.current.errors).toEqual(['Recent KEV: boom'])
  })

  it('labels each failing feed and stringifies non-Error rejections', async () => {
    fetchNvdTimeline.mockRejectedValue(new Error('t-fail'))
    fetchSeverityDistribution.mockRejectedValue(new Error('s-fail'))
    fetchRecentNvdCves.mockRejectedValue('plain string')
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(result.current.errors).toEqual([
      'CVE timeline: t-fail',
      'Severity distribution: s-fail',
      'Recent CVEs: plain string',
    ])
    expect(result.current.data.recentKev).toEqual(kev)
  })

  it('adds no error entry for an AbortError rejection but still empties that field', async () => {
    const abort = new Error('aborted')
    abort.name = 'AbortError'
    fetchSeverityDistribution.mockRejectedValue(abort)
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(result.current.errors).toEqual([])
    expect(result.current.data.severityDistribution).toEqual([])
    expect(result.current.data.nvdTimeline).toEqual(timeline)
  })

  it('reports progress labels for each feed via setOnProgress', async () => {
    const d = {
      timeline: deferred<{ items: unknown[] }>(),
      severity: deferred<{ items: unknown[] }>(),
      kev: deferred<{ items: unknown[] }>(),
      cves: deferred<{ items: unknown[] }>(),
    }
    fetchNvdTimeline.mockReturnValue(d.timeline.promise)
    fetchSeverityDistribution.mockReturnValue(d.severity.promise)
    fetchRecentKev.mockReturnValue(d.kev.promise)
    fetchRecentNvdCves.mockReturnValue(d.cves.promise)

    const { result } = renderHook(() => useThreatIntelData())
    const onProgress = vi.fn()
    act(() => result.current.setOnProgress?.(onProgress))
    expect(onProgress).not.toHaveBeenCalled()

    await act(async () => {
      d.timeline.resolve({ items: [] })
      d.severity.resolve({ items: [] })
      d.kev.resolve({ items: [] })
      d.cves.resolve({ items: [] })
    })
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(onProgress.mock.calls.map(c => c[0]).sort()).toEqual(
      ['CVE timeline', 'Recent CVEs', 'Recent KEV', 'Severity distribution'],
    )
  })

  it('reports progress for a failed feed too', async () => {
    fetchRecentKev.mockRejectedValue(new Error('x'))
    const d = deferred<{ items: unknown[] }>()
    fetchNvdTimeline.mockReturnValue(d.promise)

    const { result } = renderHook(() => useThreatIntelData())
    const onProgress = vi.fn()
    act(() => result.current.setOnProgress?.(onProgress))

    await act(async () => {
      d.resolve({ items: [] })
    })
    await waitFor(() => expect(result.current.loading).toBe(false))

    expect(onProgress).toHaveBeenCalledWith('Recent KEV')
    expect(onProgress).toHaveBeenCalledTimes(4)
  })

  it('refresh() triggers a second round of fetches and sets loading again', async () => {
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(fetchNvdTimeline).toHaveBeenCalledTimes(1)

    const next = deferred<{ items: unknown[] }>()
    fetchNvdTimeline.mockReturnValue(next.promise)
    act(() => result.current.refresh())

    expect(result.current.loading).toBe(true)
    expect(fetchNvdTimeline).toHaveBeenCalledTimes(2)
    expect(fetchSeverityDistribution).toHaveBeenCalledTimes(2)
    expect(fetchRecentKev).toHaveBeenCalledTimes(2)
    expect(fetchRecentNvdCves).toHaveBeenCalledTimes(2)

    await act(async () => {
      next.resolve({ items: [] })
    })
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data.nvdTimeline).toEqual([])
  })

  it('clears earlier errors when a refresh succeeds', async () => {
    fetchRecentKev.mockRejectedValueOnce(new Error('boom'))
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.errors).toEqual(['Recent KEV: boom']))

    act(() => result.current.refresh())
    await waitFor(() => expect(result.current.errors).toEqual([]))
    expect(result.current.data.recentKev).toEqual(kev)
  })

  it('does not apply a stale run that settles after a newer refresh', async () => {
    const run1 = {
      timeline: deferred<{ items: unknown[] }>(),
      kev: deferred<{ items: unknown[] }>(),
    }
    const run2 = {
      timeline: deferred<{ items: unknown[] }>(),
      kev: deferred<{ items: unknown[] }>(),
    }
    fetchNvdTimeline.mockReturnValueOnce(run1.timeline.promise).mockReturnValueOnce(run2.timeline.promise)
    fetchRecentKev.mockReturnValueOnce(run1.kev.promise).mockReturnValueOnce(run2.kev.promise)

    const { result } = renderHook(() => useThreatIntelData())
    act(() => result.current.refresh())
    expect(fetchNvdTimeline).toHaveBeenCalledTimes(2)

    await act(async () => {
      run2.timeline.resolve({ items: [{ month: 'B', count: 2 }] })
      run2.kev.resolve({ items: [{ cveId: 'CVE-B' }] })
    })
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data.nvdTimeline).toEqual([{ month: 'B', count: 2 }])

    await act(async () => {
      run1.timeline.resolve({ items: [{ month: 'A', count: 1 }] })
      run1.kev.reject(new Error('stale failure'))
    })

    expect(result.current.data.nvdTimeline).toEqual([{ month: 'B', count: 2 }])
    expect(result.current.data.recentKev).toEqual([{ cveId: 'CVE-B' }])
    expect(result.current.errors).toEqual([])
    expect(result.current.loading).toBe(false)
  })

  it('aborts the shared signal on unmount', async () => {
    const d = deferred<{ items: unknown[] }>()
    fetchNvdTimeline.mockReturnValue(d.promise)

    const { unmount } = renderHook(() => useThreatIntelData())
    const signals = [
      fetchNvdTimeline.mock.calls[0][0],
      fetchSeverityDistribution.mock.calls[0][0],
      fetchRecentKev.mock.calls[0][0],
      fetchRecentNvdCves.mock.calls[0][0],
    ] as AbortSignal[]
    expect(signals.every(s => s === signals[0])).toBe(true)
    expect(signals[0].aborted).toBe(false)

    unmount()
    expect(signals[0].aborted).toBe(true)

    await act(async () => {
      d.resolve({ items: timeline })
    })
  })

  it('aborts the previous signal when refresh starts a new round', async () => {
    const { result } = renderHook(() => useThreatIntelData())
    await waitFor(() => expect(result.current.loading).toBe(false))
    const first = fetchNvdTimeline.mock.calls[0][0] as AbortSignal

    act(() => result.current.refresh())
    const second = fetchNvdTimeline.mock.calls[1][0] as AbortSignal

    expect(first.aborted).toBe(true)
    expect(second.aborted).toBe(false)
    await waitFor(() => expect(result.current.loading).toBe(false))
  })
})
