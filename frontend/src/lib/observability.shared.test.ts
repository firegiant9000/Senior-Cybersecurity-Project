import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const init = vi.hoisted(() => vi.fn())
vi.mock('@sentry/react', () => ({ init }))

import { initObservability } from './observability'

type BeforeSend = (event: unknown) => unknown

function captureBeforeSend(): BeforeSend {
  initObservability()
  const options = init.mock.calls[0][0] as { beforeSend: BeforeSend }
  return options.beforeSend
}

describe('Sentry scrubber with a repeated object', () => {
  beforeEach(() => {
    init.mockClear()
    vi.stubEnv('VITE_SENTRY_DSN', 'https://public@example.invalid/1')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it('redacts a shared object every time it appears', () => {
    const shared = { email: 'a@example.com', note: 'contact b@example.com now' }
    const result = captureBeforeSend()({ first: shared, second: shared }) as {
      first: typeof shared
      second: typeof shared
    }

    for (const copy of [result.first, result.second]) {
      expect(copy.email).toBe('[redacted]')
      expect(copy.note).toBe('contact [redacted] now')
    }
    expect(JSON.stringify(result)).not.toContain('@example.com')
  })

  it('does not recurse forever on a self-referencing object', () => {
    const cyclic: Record<string, unknown> = { name: 'x', email: 'a@example.com' }
    cyclic.self = cyclic

    const result = captureBeforeSend()(cyclic) as Record<string, unknown>

    expect(result).not.toBeNull()
    expect(result.email).toBe('[redacted]')
  })
})
