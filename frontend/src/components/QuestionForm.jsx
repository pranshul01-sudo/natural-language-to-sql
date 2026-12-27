import { Button, Notice, Panel } from './ui'

const MIN_LENGTH = 3
const MAX_LENGTH = 500

/** Built from the connected database, so the examples always fit it. */
function exampleQuestions(schema) {
  const names = (schema?.tables ?? []).map((table) => table.name.replaceAll('_', ' '))
  const templates = [(name) => `How many ${name} are there?`, (name) => `Show 10 ${name}`]
  return names.slice(0, 3).map((name, i) => templates[i % 2](name))
}

export default function QuestionForm({ workspace, schema }) {
  const { question, answer, busy, error } = workspace
  const length = question.trim().length
  const canAsk = busy === null && length >= MIN_LENGTH && length <= MAX_LENGTH

  function submit(event) {
    event.preventDefault()
    if (canAsk) workspace.generate(question.trim())
  }

  return (
    <Panel title="Ask your database a question">
      <form onSubmit={submit} className="mt-3">
        <textarea
          aria-label="Question"
          rows={2}
          maxLength={MAX_LENGTH}
          value={question}
          onChange={(event) => workspace.setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              submit(event)
            }
          }}
          placeholder="Ask in plain English, then press Enter"
          className="w-full resize-y rounded-md border border-slate-300 px-3 py-2 focus:outline-2 focus:outline-teal-700"
        />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {exampleQuestions(schema).map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => workspace.setQuestion(example)}
                className="rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-600 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-teal-700"
              >
                {example}
              </button>
            ))}
          </div>
          <Button type="submit" variant="primary" disabled={!canAsk} className="ml-auto">
            {busy === 'generate' ? 'Generating…' : 'Generate SQL'}
          </Button>
        </div>
      </form>

      {error?.step === 'generate' && <Notice tone="error">{error.message}</Notice>}
      {answer?.outcome === 'clarification' && (
        <Notice tone="warning">
          <strong>More detail needed:</strong> {answer.message}
        </Notice>
      )}
      {answer?.outcome === 'unsupported' && (
        <Notice tone="warning">
          <strong>This database cannot answer that:</strong> {answer.message}
        </Notice>
      )}
      {answer?.outcome === 'sql' && answer.message && <Notice>{answer.message}</Notice>}
    </Panel>
  )
}
