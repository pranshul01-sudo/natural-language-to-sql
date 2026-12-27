import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import App from './App'

const SQL = 'SELECT status, COUNT(*) AS orders FROM public.orders GROUP BY status LIMIT 500'
const EXPLANATION = ['Reads orders.', 'Makes one group for each status.']
const VALID = { is_valid: true, issues: [], safe_sql: SQL, explanation: EXPLANATION }
const ANSWER = {
  question: 'Orders by status?', outcome: 'sql', sql: 'select ...', message: null,
  tables: [{ schema_name: 'public', name: 'orders', reason: 'matched' }],
  model: 'fake-1', llm_ms: 12, validation: VALID, explanation: EXPLANATION,
  failed_attempts: [], history_id: 7,
}
const RESULT = {
  columns: [{ name: 'status', kind: 'text' }, { name: 'orders', kind: 'number' }],
  rows: [['shipped', 5], ['delivered', 1078], ['cancelled', 112]],
  row_count: 3, may_have_more_rows: false, execution_ms: 7.2,
  sql: SQL, explanation: EXPLANATION, validation_ms: 2, history_id: 7,
}
const ENTRY = {
  id: 3, question: 'Old question', generated_sql: 'SELECT 1', submitted_sql: 'SELECT 2',
  status: 'succeeded', error_code: null, execution_ms: 4, row_count: 1,
  created_at: '2026-12-27T17:33:01Z',
}
const SCHEMA = {
  tables: [{
    schema_name: 'public', name: 'order_items', primary_key: ['id'], foreign_keys: [],
    columns: [{ name: 'id', data_type: 'INTEGER' }],
  }],
}

const reply = (body, status = 200) => () => Promise.resolve(Response.json(body, { status }))
const failure = (status, code, detail) => reply({ code, detail }, status)

/** Replace a route to change what the fake API says. Every call is recorded. */
let routes
let calls

beforeEach(() => {
  calls = []
  routes = {
    'GET /api/database/status': reply({ connected: true, database: 'company_db', server_version: '17.12' }),
    'POST /api/database/connect': reply({ connected: true, database: 'company_db', server_version: '17.12' }),
    'GET /api/database/schema': reply(SCHEMA),
    'GET /api/query/history': reply({ entries: [ENTRY], next_before_id: null }),
    'POST /api/query/generate': reply(ANSWER),
    'POST /api/query/validate': reply(VALID),
    'POST /api/query/execute': reply(RESULT),
    'POST /api/query/history/3/run': reply(RESULT),
  }
  vi.stubGlobal('fetch', (url, { method, body, signal }) => {
    const [path, query] = url.split('?')
    calls.push({ route: `${method} ${path}`, query, body: body && JSON.parse(body) })
    return new Promise((resolve, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason))
      routes[`${method} ${path}`]().then(resolve, reject)
    })
  })
})

const callsTo = (route) => calls.filter((call) => call.route === route)
const button = (name) => screen.getByRole('button', { name })
const editor = () => screen.getByRole('textbox', { name: 'SQL' })
const panel = (name) => within(screen.getByRole('region', { name }))

async function ask(question = 'Orders by status?') {
  const user = userEvent.setup()
  render(<App />)
  await user.type(screen.getByRole('textbox', { name: 'Question' }), question)
  await user.click(button('Generate SQL'))
  return user
}

async function askAndRun() {
  const user = await ask()
  await screen.findByText('Valid')
  await user.click(button('Execute'))
  await screen.findByText('3 rows in 7 ms')
  return user
}

const column = (index) =>
  within(screen.getByRole('table')).getAllByRole('row').slice(1).map((row) => row.cells[index].textContent)

it('goes from a question to checked SQL without running it', async () => {
  await ask()

  expect(await screen.findByText('Valid')).toBeVisible()
  expect(editor()).toHaveValue(SQL)
  expect(screen.getByText('Makes one group for each status.')).toBeVisible()
  expect(callsTo('POST /api/query/execute')).toEqual([])
})

it('runs the SQL shown in the editor and saves it with its question', async () => {
  await askAndRun()

  expect(callsTo('POST /api/query/execute')[0].body).toEqual({ sql: SQL, history_id: 7 })
  expect(column(0)).toEqual(['shipped', 'delivered', 'cancelled'])
  // Loaded at the start, after the question and after the run.
  expect(callsTo('GET /api/query/history')).toHaveLength(3)
})

it('sorts up, down and back to the order of the query', async () => {
  const user = await askAndRun()
  const header = () => screen.getByRole('button', { name: /^orders/ })

  await user.click(header())
  expect(column(1)).toEqual(['5', '112', '1078'])
  await user.click(header())
  expect(column(1)).toEqual(['1078', '112', '5'])
  await user.click(header())
  expect(column(1)).toEqual(['5', '1078', '112'])
})

it('shows a chart on request', async () => {
  const user = await askAndRun()

  await user.click(button('Show chart'))

  const chart = await screen.findByRole('figure', {}, { timeout: 4000 })
  expect(chart).toHaveTextContent('orders by status')
  // One bar for each row, labelled with its value.
  expect(within(chart).getByText('1,078')).toBeInTheDocument()
  expect(screen.queryByRole('table')).toBeNull()
})

it('withdraws the explanation and the valid mark as soon as the SQL is edited', async () => {
  const user = await askAndRun()

  await user.type(editor(), ' ')

  expect(screen.getByText('Not checked')).toBeVisible()
  expect(screen.queryByText('Makes one group for each status.')).toBeNull()
  expect(screen.getByText(/results belong to the earlier version/)).toBeVisible()
})

it('saves edited SQL as its own entry, not under the old question', async () => {
  const user = await askAndRun()

  await user.clear(editor())
  await user.type(editor(), 'SELECT 5')
  await user.click(button('Execute'))

  await waitFor(() => expect(callsTo('POST /api/query/execute')).toHaveLength(2))
  expect(callsTo('POST /api/query/execute')[1].body).toEqual({ sql: 'SELECT 5', history_id: null })
})

it('refuses to run rejected SQL until it is changed', async () => {
  const issues = [{ code: 'not_read_only', message: 'Only SELECT queries are allowed.' }]
  const validation = { is_valid: false, issues, safe_sql: null }
  routes['POST /api/query/generate'] = reply({ ...ANSWER, sql: 'DROP TABLE x', validation, explanation: [] })
  const user = await ask()

  expect(await screen.findByText('Only SELECT queries are allowed.')).toBeVisible()
  expect(editor()).toHaveValue('DROP TABLE x')
  expect(button('Execute')).toBeDisabled()

  await user.clear(editor())
  await user.type(editor(), 'SELECT 1')
  expect(button('Execute')).toBeEnabled()
})

it('shows how wrong SQL was corrected', async () => {
  const failed_attempts = [{ sql: 'SELECT cost', problems: ['Unknown column: cost.'] }]
  routes['POST /api/query/generate'] = reply({ ...ANSWER, failed_attempts })
  const user = await ask()

  await user.click(await screen.findByText(/Corrected once/))

  expect(screen.getByText('Unknown column: cost.')).toBeVisible()
})

it('passes on a question from the LLM', async () => {
  const message = 'Best by revenue or by count?'
  routes['POST /api/query/generate'] = reply({
    ...ANSWER, outcome: 'clarification', sql: null, message, validation: null, explanation: [],
  })
  await ask()

  expect(await screen.findByText(message)).toBeVisible()
  expect(editor()).toHaveValue('')
  expect(button('Execute')).toBeDisabled()
})

it.each([
  ['generate', 'Generate SQL', 'The LLM is unavailable.'],
  ['execute', 'Execute', 'The query took too long.'],
])('shows an error from %s and can try again', async (path, name, detail) => {
  const working = routes[`POST /api/query/${path}`]
  routes[`POST /api/query/${path}`] = failure(503, 'x', detail)
  const user = await ask()
  if (path === 'execute') {
    await screen.findByText('Valid')
    await user.click(button('Execute'))
  }
  expect(await screen.findByRole('alert')).toHaveTextContent(detail)

  routes[`POST /api/query/${path}`] = working
  await user.click(button(name))

  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
})

it('says when a result is empty or cut off', async () => {
  routes['POST /api/query/execute'] = reply({ ...RESULT, rows: [], row_count: 0 })
  const user = await ask()
  await screen.findByText('Valid')
  await user.click(button('Execute'))
  expect(await screen.findByText(/no rows matched/)).toBeVisible()
  expect(button('Download CSV')).toBeDisabled()

  routes['POST /api/query/execute'] = reply({ ...RESULT, may_have_more_rows: true })
  await user.click(button('Execute'))
  expect(await screen.findByText(/Only the first 3 rows were loaded/)).toBeVisible()
})

it('splits long results into pages', async () => {
  const rows = Array.from({ length: 60 }, (_, i) => [`s${i}`, i])
  routes['POST /api/query/execute'] = reply({ ...RESULT, rows, row_count: 60 })
  const user = await ask()
  await screen.findByText('Valid')
  await user.click(button('Execute'))
  await screen.findByText('Rows 1–25 of 60')

  await user.click(button('Next'))
  await user.click(button('Next'))

  expect(screen.getByText('Rows 51–60 of 60')).toBeVisible()
  expect(column(0)).toHaveLength(10)
  expect(button('Next')).toBeDisabled()
})

it('reopens an earlier query, using the edited SQL, without running it', async () => {
  const user = userEvent.setup()
  render(<App />)

  await user.click(await screen.findByRole('button', { name: /^Old question/ }))

  expect(await screen.findByText('Valid')).toBeVisible()
  expect(screen.getByRole('textbox', { name: 'Question' })).toHaveValue('Old question')
  expect(editor()).toHaveValue('SELECT 2')
  expect(callsTo('POST /api/query/validate')[0].body).toEqual({ sql: 'SELECT 2' })
  expect(callsTo('POST /api/query/execute')).toEqual([])
})

it('runs an earlier query again', async () => {
  const user = userEvent.setup()
  render(<App />)

  await user.click(await screen.findByRole('button', { name: 'Run again: Old question' }))

  expect(await screen.findByText('3 rows in 7 ms')).toBeVisible()
  expect(callsTo('POST /api/query/history/3/run')).toHaveLength(1)
})

it('ignores an answer that arrives after the user has moved on', async () => {
  let answerLate
  routes['POST /api/query/generate'] = () =>
    new Promise((resolve) => (answerLate = () => resolve(Response.json(ANSWER))))
  const user = await ask()
  await user.click(await screen.findByRole('button', { name: /^Old question/ }))
  await screen.findByText('Valid')

  answerLate()
  await new Promise((resolve) => setTimeout(resolve, 20))

  expect(editor()).toHaveValue('SELECT 2')
})

it('explains what to do when the backend is not running', async () => {
  for (const route of Object.keys(routes)) {
    // This is how Vite's proxy answers when it cannot reach the backend.
    routes[route] = () => Promise.resolve(new Response('', { status: 500 }))
  }
  render(<App />)

  expect(await screen.findByText('Offline')).toBeVisible()
  expect(screen.getAllByText(/Check that the backend is running/)[0]).toBeVisible()
})

it('reconnects on request', async () => {
  const workingHistory = routes['GET /api/query/history']
  routes['GET /api/database/status'] = reply({ connected: false, database: 'company_db', message: 'Check it.' })
  routes['GET /api/query/history'] = failure(503, 'history_unavailable', 'No history.')
  const user = userEvent.setup()
  render(<App />)
  expect(await screen.findByText('Check it.')).toBeVisible()
  expect(await screen.findByText('No history.')).toBeVisible()

  routes['GET /api/query/history'] = workingHistory
  await user.click(button('Reconnect'))

  expect(await screen.findByText('Connected')).toBeVisible()
  expect(await screen.findByRole('button', { name: /^Old question/ })).toBeVisible()
  expect(screen.queryByText('No history.')).toBeNull()
  expect(panel('Tables').getByText('order_items')).toBeVisible()
  expect(button('How many order items are there?')).toBeVisible()
})
