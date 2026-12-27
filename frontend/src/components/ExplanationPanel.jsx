import { Panel } from './ui'

export default function ExplanationPanel({ steps }) {
  return (
    <Panel title="Query explanation">
      <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm text-slate-700">
        {steps.map((step, i) => (
          <li key={i}>{step}</li>
        ))}
      </ol>
    </Panel>
  )
}
