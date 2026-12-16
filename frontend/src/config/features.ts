/**
 * Build-time feature flags (Vite inlines import.meta.env at build).
 * Read inside a function so tests can toggle them with vi.stubEnv.
 */

/**
 * The public, logged-out readiness check (/check and its landing CTA).
 * Keep in step with the backend's ENABLE_PUBLIC_READINESS: the API 404s while that is off.
 */
export function isPublicReadinessEnabled(): boolean {
  return import.meta.env.VITE_ENABLE_PUBLIC_READINESS === 'true'
}
