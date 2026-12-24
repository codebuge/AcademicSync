'use client'

import { useEffect, useMemo, useState } from 'react'
import { BarChart3, Loader2 } from 'lucide-react'
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import api from '@/lib/api'
import { getGpaColor } from '@/lib/utils'
import type { GpaHistoryComparison } from '@/types/academic-planning'

/**
 * Grade ordering for the stacked bar, best first, so the chart reads
 * top-to-bottom like a transcript rather than in hash order. Excluded codes
 * sit at the end — they're visible but carry no grade points.
 */
const GRADE_ORDER = [
  'A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D+', 'D', 'D-', 'F',
  'I', 'P', 'NP', 'W', 'FRZ',
]

// Green through amber to red, then slate for the excluded codes.
const GRADE_COLOR: Record<string, string> = {
  'A+': '#10b981', A: '#10b981', 'A-': '#34d399',
  'B+': '#38bdf8', B: '#38bdf8', 'B-': '#7dd3fc',
  'C+': '#f59e0b', C: '#f59e0b', 'C-': '#fbbf24',
  'D+': '#fb7185', D: '#fb7185', 'D-': '#fda4af',
  F: '#ef4444',
  I: '#64748b', P: '#64748b', NP: '#64748b', W: '#64748b', FRZ: '#64748b',
}

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null
  return (
    <div className="glass-panel rounded-xl px-3 py-2 text-xs border border-white/10">
      <p className="font-semibold text-white mb-1">{label}</p>
      {payload
        .filter((e: any) => e.value)
        .map((e: any) => (
          <p key={e.name} style={{ color: e.color || e.fill }}>
            {e.name}:{' '}
            <strong className="tabular-nums">
              {typeof e.value === 'number' && !Number.isInteger(e.value)
                ? e.value.toFixed(2)
                : e.value}
            </strong>
          </p>
        ))}
    </div>
  )
}

export function SemesterComparison() {
  const [data, setData] = useState<GpaHistoryComparison | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    api.get<GpaHistoryComparison>('/gpa/history')
      .then(({ data }) => { if (!cancelled) setData(data) })
      .catch(() => { /* section stays hidden rather than breaking the page */ })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  // Every grade that actually appears, in transcript order — so the stacked
  // bar has one series per real grade rather than a fixed 18.
  const gradesPresent = useMemo(() => {
    if (!data) return []
    const seen = new Set<string>()
    for (const s of data.semesters) {
      for (const g of Object.keys(s.grade_distribution)) seen.add(g)
    }
    return GRADE_ORDER.filter((g) => seen.has(g))
      .concat([...seen].filter((g) => !GRADE_ORDER.includes(g)).sort())
  }, [data])

  const distributionRows = useMemo(() => {
    if (!data) return []
    return data.semesters.map((s) => ({
      semester: s.semester,
      ...Object.fromEntries(gradesPresent.map((g) => [g, s.grade_distribution[g] ?? 0])),
    }))
  }, [data, gradesPresent])

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-400 py-6">
        <Loader2 size={14} className="animate-spin" /> Loading semester comparison…
      </div>
    )
  }

  if (!data) return null

  if (data.semesters.length === 0) {
    return (
      <div className="glass-card rounded-2xl p-6 text-sm text-slate-400">
        No verified grades yet — the semester comparison appears once grades are in.
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
        <div className="flex items-center gap-2">
          <BarChart3 size={16} className="text-emerald-400" />
          <h2 className="text-sm font-semibold text-white">Semester comparison</h2>
        </div>
        <span className="text-xs text-slate-400">
          CGPA{' '}
          <strong className={`tabular-nums ${getGpaColor(data.overall_cgpa)}`}>
            {data.overall_cgpa.toFixed(2)}
          </strong>
        </span>
        <span className="text-xs text-slate-400 tabular-nums">
          {data.total_credit_hours} credit hours over {data.semesters.length}{' '}
          {data.semesters.length === 1 ? 'semester' : 'semesters'}
        </span>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* GPA trend */}
        <div className="glass-card rounded-2xl p-5">
          <h3 className="text-xs font-medium text-slate-400 mb-3">
            GPA trend &amp; credit load
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.semesters} margin={{ top: 4, right: 8, bottom: 0, left: -20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="semester" tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                <YAxis yAxisId="gpa" domain={[0, 4]} tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                <YAxis yAxisId="cr" orientation="right" tick={{ fill: '#64748b', fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip content={<ChartTooltip />} />
                <Legend wrapperStyle={{ fontSize: 11, color: '#94a3b8' }} />
                <Line yAxisId="gpa" type="monotone" dataKey="gpa" name="Semester GPA" stroke="#38bdf8" strokeWidth={2} dot={{ r: 3 }} />
                <Line yAxisId="gpa" type="monotone" dataKey="cumulative_gpa" name="CGPA" stroke="#10b981" strokeWidth={2} dot={{ r: 3 }} />
                <Line yAxisId="cr" type="monotone" dataKey="credit_hours" name="Credit hours" stroke="#64748b" strokeWidth={1.5} strokeDasharray="4 3" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Grade distribution */}
        <div className="glass-card rounded-2xl p-5">
          <h3 className="text-xs font-medium text-slate-400 mb-3">
            Grade distribution per semester
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={distributionRows} margin={{ top: 4, right: 8, bottom: 0, left: -20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="semester" tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                <YAxis allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
                <Legend wrapperStyle={{ fontSize: 11, color: '#94a3b8' }} />
                {gradesPresent.map((grade) => (
                  <Bar
                    key={grade}
                    dataKey={grade}
                    name={grade}
                    stackId="grades"
                    fill={GRADE_COLOR[grade] ?? '#64748b'}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Table — the same numbers, readable without hovering a chart */}
      <div className="glass-card rounded-2xl p-5 overflow-x-auto">
        <table className="w-full text-sm min-w-[480px]">
          <thead>
            <tr className="text-xs text-slate-400 border-b border-white/10">
              <th className="text-left font-medium pb-2">Semester</th>
              <th className="text-right font-medium pb-2">GPA</th>
              <th className="text-right font-medium pb-2">CGPA after</th>
              <th className="text-right font-medium pb-2">Credits</th>
              <th className="text-right font-medium pb-2">Courses</th>
            </tr>
          </thead>
          <tbody>
            {data.semesters.map((s) => (
              <tr key={s.semester} className="border-b border-white/5 last:border-0">
                <td className="py-2.5 text-white">{s.semester}</td>
                <td className={`py-2.5 text-right font-semibold tabular-nums ${getGpaColor(s.gpa)}`}>
                  {s.gpa.toFixed(2)}
                </td>
                <td className={`py-2.5 text-right tabular-nums ${getGpaColor(s.cumulative_gpa)}`}>
                  {s.cumulative_gpa.toFixed(2)}
                </td>
                <td className="py-2.5 text-right text-slate-300 tabular-nums">{s.credit_hours}</td>
                <td className="py-2.5 text-right text-slate-300 tabular-nums">{s.course_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
