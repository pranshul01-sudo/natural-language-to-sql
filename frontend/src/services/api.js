const REQUEST_TIMEOUT_MS = 5000

/** Fetch backend health. Rejects on network errors, timeouts and non-2xx replies. */
export async function getHealth(signal) {
  const response = await fetch('/api/health', {
    signal: AbortSignal.any([signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]),
  })
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`)
  }
  return response.json()
}
