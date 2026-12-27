import { useEffect, useRef, useState } from 'react'
import { executeSql, generateSql, runHistoryEntry, validateSql } from '../services/api'

const EMPTY = {
  question: '',
  // The reply to the question: outcome, message, tables, timings and failed attempts.
  answer: null,
  // The text in the editor. The user can change it.
  sql: '',
  // The history entry that this SQL came from, and its SQL before any edit.
  historyId: null,
  historySql: null,
  // The last check, and the exact text it was about. An edit makes the two differ.
  check: null,
  checkedSql: null,
  result: null,
  resultSql: null,
  runNumber: 0,
  error: null,
  // 'generate', 'validate' or 'execute' while waiting for the API.
  busy: null,
}

/** The question, its SQL and its result, and everything a user can do with them. */
export function useWorkspace({ onSaved }) {
  const [state, setState] = useState(EMPTY)
  const running = useRef(null)

  useEffect(() => () => running.current?.abort(), [])

  function change(patch) {
    setState((current) => ({ ...current, ...patch }))
  }

  /** Run one request. A newer request cancels it, so a late reply is never shown. */
  async function send(busy, patch, call, onSuccess) {
    running.current?.abort()
    const controller = new AbortController()
    running.current = controller
    change({ ...patch, busy, error: null })
    try {
      const reply = await call(controller.signal)
      if (controller.signal.aborted) return
      setState((current) => ({ ...current, ...onSuccess(reply, current), busy: null }))
    } catch (error) {
      if (controller.signal.aborted) return
      change({ busy: null, error: { step: busy, message: error.message, code: error.code } })
    }
    // Failed runs are part of the history too.
    if (busy !== 'validate') onSaved()
  }

  function generate(question) {
    // Clear everything first: old SQL under a new question would look like its answer.
    const patch = { ...EMPTY, runNumber: state.runNumber, question }
    return send('generate', patch, (signal) => generateSql(question, signal), (answer) => {
      const sql = answer.validation?.safe_sql ?? answer.sql ?? ''
      return {
        answer,
        sql,
        historyId: answer.history_id,
        historySql: sql,
        check: answer.validation && { ...answer.validation, explanation: answer.explanation },
        checkedSql: sql,
      }
    })
  }

  function validate(sql = state.sql, patch = {}) {
    return send('validate', patch, (signal) => validateSql(sql, signal), (check) => ({
      check,
      checkedSql: sql,
    }))
  }

  const showResult = (sql) => (result, current) => ({
    result,
    resultSql: sql,
    runNumber: current.runNumber + 1,
    check: { is_valid: true, issues: [], explanation: result.explanation },
    checkedSql: sql,
  })

  function execute() {
    const { sql, historySql } = state
    // Edited SQL gets its own entry. Under the old question it could look like the answer.
    const historyId = sql.trim() === historySql?.trim() ? state.historyId : null
    const patch = { result: null, resultSql: null }
    return send('execute', patch, (signal) => executeSql(sql, historyId, signal), showResult(sql))
  }

  /** Put an earlier query back in the editor. Checking it again also explains it. */
  function openEntry(entry) {
    const sql = entry.submitted_sql ?? entry.generated_sql ?? ''
    const patch = { ...EMPTY, runNumber: state.runNumber, ...fromEntry(entry, sql) }
    if (sql) return validate(sql, patch)
    running.current?.abort()
    change(patch)
  }

  function runEntry(entry) {
    const sql = entry.submitted_sql ?? entry.generated_sql
    const patch = { ...EMPTY, runNumber: state.runNumber, ...fromEntry(entry, sql) }
    return send('execute', patch, (signal) => runHistoryEntry(entry.id, signal), showResult(sql))
  }

  return {
    ...state,
    isChecked: state.check !== null && state.sql === state.checkedSql,
    isResultCurrent: state.sql === state.resultSql,
    setQuestion: (question) => change({ question }),
    setSql: (sql) => change({ sql }),
    generate,
    validate: () => validate(),
    execute,
    openEntry,
    runEntry,
  }
}

const fromEntry = (entry, sql) => ({
  question: entry.question ?? '',
  sql,
  historyId: entry.id,
  historySql: sql,
})
