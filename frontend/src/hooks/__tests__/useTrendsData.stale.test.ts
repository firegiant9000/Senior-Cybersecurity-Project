import { act, renderHook, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'

const fetchTemporalTrends = vi.fn()
vi.mock('../../api/tabsApi', () => ({
  fetchTemporalTrends: (...a: unknown[]) => fetchTemporalTrends(...a),
  fetchAttackTypeOptions: () => Promise.resolve({ attack_types: [] }),
}))

import { useTrendsData } from '../useTrendsData'

function deferred<T>() {
  let resolve!: (v: T) => void
  const promise = new Promise<T>(r => { resolve = r })
  return { promise, resolve }
}

const rows = (year: number) => [{ year, complaint_count: 1, total_loss: 1, avg_loss_per_incident: 1 }]

it.each(['before', 'after'])('ignores a superseded response that lands %s the newer one', async order => {
  fetchTemporalTrends.mockReset()
  const older = deferred<{ items: unknown[] }>()
  const newer = deferred<{ items: unknown[] }>()
  fetchTemporalTrends.mockReturnValueOnce(older.promise).mockReturnValueOnce(newer.promise)

  const { result } = renderHook(() => useTrendsData())
  act(() => result.current.setSector('Education'))
  expect(fetchTemporalTrends).toHaveBeenCalledTimes(2)

  if (order === 'before') {
    await act(async () => { older.resolve({ items: rows(2022) }) })
    expect(result.current.loading).toBe(true)
    expect(result.current.data.trends).toEqual([])
  }
  await act(async () => { newer.resolve({ items: rows(2023) }) })
  await waitFor(() => expect(result.current.loading).toBe(false))
  if (order === 'after') await act(async () => { older.resolve({ items: rows(2022) }) })

  expect(result.current.data.trends).toEqual(rows(2023))
})
