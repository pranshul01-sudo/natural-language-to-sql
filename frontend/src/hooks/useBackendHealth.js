import { useEffect, useState } from 'react'
import { getHealth } from '../services/api'

const CHECKING = { status: 'checking', health: null }

/** Tracks whether the API is reachable: 'checking' | 'online' | 'offline'. */
export function useBackendHealth() {
  const [state, setState] = useState(CHECKING)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    getHealth(controller.signal)
      .then((health) => ({ status: 'online', health }))
      .catch(() => ({ status: 'offline', health: null }))
      .then((result) => {
        // Ignore replies that arrive after unmount or after a newer attempt.
        if (!controller.signal.aborted) setState(result)
      })

    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState(CHECKING)
    setAttempt((current) => current + 1)
  }

  return { ...state, retry }
}
