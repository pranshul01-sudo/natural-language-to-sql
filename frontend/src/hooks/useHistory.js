import { useEffect, useState } from 'react'
import { getHistory } from '../services/api'

/** Earlier queries, newest first, loaded one page at a time. */
export function useHistory() {
  const [state, setState] = useState({ entries: null, nextBeforeId: null, error: null })
  // Setting a new request object loads that page. No beforeId means the newest entries.
  const [request, setRequest] = useState({ beforeId: null })

  useEffect(() => {
    const controller = new AbortController()
    const { beforeId } = request
    getHistory(beforeId, controller.signal)
      .then((page) => (current) => ({
        entries: beforeId ? [...current.entries, ...page.entries] : page.entries,
        nextBeforeId: page.next_before_id,
        error: null,
      }))
      .catch((error) => (current) => ({ ...current, error: error.message }))
      .then((update) => {
        if (!controller.signal.aborted) setState(update)
      })
    return () => controller.abort()
  }, [request])

  return {
    ...state,
    reload: () => setRequest({ beforeId: null }),
    loadMore: () => setRequest({ beforeId: state.nextBeforeId }),
  }
}
