import { useEffect, useState } from 'react'
import { getDatabaseStatus, getSchema, reconnectDatabase } from '../services/api'

const CHECKING = { status: 'checking', database: null, message: null, schema: null }

async function connect(signal, reconnect) {
  try {
    const info = await (reconnect ? reconnectDatabase(signal) : getDatabaseStatus(signal))
    if (!info.connected) return { status: 'offline', ...info, schema: null }
    return { status: 'connected', ...info, schema: await getSchema(signal) }
  } catch (error) {
    return { status: 'offline', database: null, message: error.message, schema: null }
  }
}

/** The database's status and schema. status: 'checking' | 'connected' | 'offline'. */
export function useConnection() {
  const [state, setState] = useState(CHECKING)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    connect(controller.signal, attempt > 0).then((result) => {
      // Ignore replies that arrive after unmount or after a newer attempt.
      if (!controller.signal.aborted) setState(result)
    })
    return () => controller.abort()
  }, [attempt])

  function reconnect() {
    setState(CHECKING)
    setAttempt((current) => current + 1)
  }

  return { ...state, reconnect }
}
