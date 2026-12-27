import { useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { parseDate } from '../lib/chooseChart'

const COLOR = '#0d9488'
const GRID = '#e2e8f0'
const TICK = { fill: '#64748b', fontSize: 12 }
const MAX_TICKS = 6

const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 })
const compact = new Intl.NumberFormat(undefined, { notation: 'compact' })
const month = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', month: 'short', year: 'numeric' })
const day = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', day: 'numeric', month: 'short', year: '2-digit' })

const axisNumber = (value) => (Math.abs(value) >= 10_000 ? compact : number).format(value)
const shorten = (text) => (text.length > 18 ? `${text.slice(0, 17)}…` : text)
// Both charts include zero, or small differences would look large.
const zeroOrLess = (min) => Math.min(0, min)
const zeroOrMore = (max) => Math.max(0, max)

export default function ResultChart({ chart, columns, rows }) {
  const [measure, setMeasure] = useState(chart.measures[0])
  const [labelName, valueName] = [columns[chart.label].name, columns[measure].name]
  const data = rows.map((row) => ({
    label: String(row[chart.label]),
    time: chart.type === 'line' ? parseDate(row[chart.label]) : undefined,
    value: row[measure],
  }))

  return (
    <figure className="mt-4">
      <figcaption className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
        {chart.measures.length > 1 ? (
          <select
            aria-label="Value to show"
            value={measure}
            onChange={(event) => setMeasure(Number(event.target.value))}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {chart.measures.map((column) => (
              <option key={column} value={column}>
                {columns[column].name}
              </option>
            ))}
          </select>
        ) : (
          <strong className="font-medium">{valueName}</strong>
        )}{' '}
        by {labelName}
      </figcaption>
      {/* Clipped, because the hover line can stick out while the window shrinks. */}
      <div className="mt-3 overflow-hidden">
        {chart.type === 'line' ? (
          <TimeLine data={data} valueName={valueName} />
        ) : (
          <CategoryBars data={data} valueName={valueName} />
        )}
      </div>
    </figure>
  )
}

function CategoryBars({ data, valueName }) {
  // Room for the longest value beside the longest bar.
  const labelWidth = 16 + 7 * Math.max(...data.map((point) => formatValue(point.value).length))
  return (
    <ResponsiveContainer width="100%" height={data.length * 34 + 16}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: labelWidth, bottom: 4, left: 0 }}>
        {/* Every bar carries its value, so the axis would only repeat them. */}
        <XAxis type="number" hide domain={[zeroOrLess, zeroOrMore]} />
        <YAxis
          type="category"
          dataKey="label"
          width={130}
          interval={0}
          tick={TICK}
          tickFormatter={shorten}
          tickLine={false}
          axisLine={{ stroke: GRID }}
        />
        <Tooltip cursor={{ fill: '#f1f5f9' }} content={<ChartTooltip valueName={valueName} />} />
        <Bar dataKey="value" fill={COLOR} barSize={20} radius={[0, 4, 4, 0]} isAnimationActive={false}>
          <LabelList dataKey="value" position="right" formatter={formatValue} fill="#334155" fontSize={12} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

function TimeLine({ data, valueName }) {
  // Real time positions, so a missing month shows as a gap in distance.
  const sorted = data.toSorted((a, b) => a.time - b.time)
  const isMonthly = sorted.every(({ time }) => new Date(time).getUTCDate() === 1)
  const points = sorted.map((point) => ({
    ...point,
    label: isMonthly ? month.format(point.time) : point.label.replace(/ 00:00:00\S*$/, ''),
  }))
  const step = Math.ceil(points.length / MAX_TICKS)
  const ticks = points.filter((_, i) => i % step === 0).map((point) => point.time)
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={points} margin={{ top: 8, right: 24, bottom: 4, left: 0 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis
          type="number"
          scale="time"
          dataKey="time"
          domain={['dataMin', 'dataMax']}
          ticks={ticks}
          tick={TICK}
          tickFormatter={(time) => (isMonthly ? month : day).format(time)}
          tickLine={false}
          axisLine={{ stroke: GRID }}
        />
        <YAxis domain={[zeroOrLess, 'auto']} tick={TICK} tickFormatter={axisNumber} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ stroke: '#94a3b8' }} content={<ChartTooltip valueName={valueName} />} />
        <Line
          dataKey="value"
          stroke={COLOR}
          strokeWidth={2}
          dot={points.length <= 40 && { r: 4, fill: COLOR, stroke: '#fff', strokeWidth: 2 }}
          activeDot={{ r: 5, fill: COLOR, stroke: '#fff', strokeWidth: 2 }}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  )
}

const formatValue = (value) => (typeof value === 'number' ? number.format(value) : '')

function ChartTooltip({ active, payload, valueName }) {
  const point = payload?.[0]?.payload
  if (!active || !point) return null
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm">
      <p className="text-slate-500">{point.label}</p>
      <p className="font-medium text-slate-900">
        {valueName}: {formatValue(point.value) || 'no value'}
      </p>
    </div>
  )
}
