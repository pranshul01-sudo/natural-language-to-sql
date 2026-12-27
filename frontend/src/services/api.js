const API_OFFLINE =
  'The API did not respond. Check that the backend is running, then try again.'

/** An error whose message is safe and useful to show to the user. */
export class ApiError extends Error {
  constructor(message, code) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

async function request(path, { method = 'GET', body, signal, timeoutMs = 15_000 } = {}) {
  const timeout = AbortSignal.timeout(timeoutMs)
  let response
  let payload
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body && { 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    })
    payload = await response.json()
  } catch (error) {
    if (signal?.aborted) throw error
    if (timeout.aborted) throw new ApiError('The API took too long to answer.', 'timeout')
    // A reply that is not JSON comes from the proxy in front of a backend that is down.
    throw new ApiError(API_OFFLINE, 'api_offline')
  }
  if (!response.ok) throw new ApiError(describe(payload.detail), payload.code)
  return payload
}

/** FastAPI sends text for its own errors and a list for invalid requests. */
function describe(detail) {
  if (Array.isArray(detail)) return detail.map((problem) => problem.msg).join('. ')
  return detail ?? 'The request failed.'
}

export const getDatabaseStatus = (signal) => request('/database/status', { signal })

export const reconnectDatabase = (signal) =>
  request('/database/connect', { method: 'POST', signal, timeoutMs: 30_000 })

export const getSchema = (signal) => request('/database/schema', { signal, timeoutMs: 30_000 })

// Long, because an answer can take three LLM calls.
export const generateSql = (question, signal) =>
  request('/query/generate', { method: 'POST', body: { question }, signal, timeoutMs: 180_000 })

export const validateSql = (sql, signal) =>
  request('/query/validate', { method: 'POST', body: { sql }, signal, timeoutMs: 30_000 })

export const executeSql = (sql, historyId, signal) =>
  request('/query/execute', {
    method: 'POST',
    body: { sql, history_id: historyId },
    signal,
    timeoutMs: 60_000,
  })

export function getHistory(beforeId, signal) {
  const query = beforeId ? `?limit=10&before_id=${beforeId}` : '?limit=10'
  return request(`/query/history${query}`, { signal })
}

export const runHistoryEntry = (id, signal) =>
  request(`/query/history/${id}/run`, { method: 'POST', signal, timeoutMs: 60_000 })
