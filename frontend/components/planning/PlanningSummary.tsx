'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ArrowUpRight, Loader2, Target, TrendingUp } from 'lucide-react'
import {
  Area, AreaChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'
import api from '@/lib/api'
import { getGpaColor } from '@/lib/utils'
import { NotificationFeed } from '@/components/planning/NotificationFeed'
import type { DashboardSummary } from '@/types/academic-planning'

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null
  return (
    <div className="glass-panel rounded-xl px-3 py-2 text-xs border border-white/10">
      <p className="font-semibold text-white mb-1">{label}</p>
      {payload.map((e: { name: string; value: number; color: string }) => (
        <p key={e.name} style={{ color: e.color }}>
          {e.name}: <strong className="tabular-nums">{Number(e.value).toFixed(2)}</strong>
        </p>
      ))}
    </div>
  )
}

function GoalProgressCard({ summary }: { summary: DashboardSummary }) {
  if (summary.target_gpa === null) {
    return (
      <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
        <div>
          <div className="flex items-center gap-2 mb-2">
            <Target size={16} className="text-emerald-400" />
            <h2 className="text-sm font-semibold text-white">No goal set</h2>
          </div>
          <p className="text-xs text-slate-400">
            Set a target GPA to see what it takes to reach it.
          </p>
        </div>
        <Link
          href="/goals"
          className="mt-4 inline-flex items-center gap-1.5 text-xs text-emerald-400 hover:text-emerald-300 transition-colors"
        >
          Set a goal <ArrowUpRight size={13} />
        </Link>
      </div>
    )
  }

  const progress = summary.goal_progress_percent ?? 0
  const scenarios = summary.scenarios

  return (
    <div className="glass-card rounded-2xl p-5">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <Target size={16} className="text-emerald-400" />
          <h2 className="text-sm font-semibold text-white">Goal progress</h2>
        </div>
        <Link href="/goals" className="text-slate-500 hover:text-emerald-400 transition-colors">
          <ArrowUpRight size={14} />
        </Link>
      </div>

      <div className="flex items-baseline gap-2">
        <span className={`text-3xl font-bold tabular-nums ${getGpaColor(summary.current_cgpa)}`}>
          {summary.current_cgpa.toFixed(2)}
        </span>
        <span className="text-sm text-slate-400 tabular-nums">
          / {summary.target_gpa.toFixed(2)} target
        </span>
      </div>

      <div className="mt-3 h-2 rounded-full bg-white/5 overflow-hidden">
        <div
          className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-cyan-400 transition-all duration-500"
          style={{ width: `${Math.min(100, Math.max(0, progress))}%` }}
        />
      </div>
      <p className="text-xs text-slate-400 mt-1.5 tabular-nums">
        {progress.toFixed(0)}% of target
      </p>

      {summary.projected_graduation_gpa !== null && (
        <p className="text-xs text-slate-400 mt-3 pt-3 border-t border-white/10">
          Projected on your current average:{' '}
          <strong className={`tabular-nums ${getGpaColor(summary.projected_graduation_gpa)}`}>
            {summary.projected_graduation_gpa.toFixed(2)}
          </strong>
        </p>
      )}

      {/* Say plainly when the target can no longer be reached. */}
      {scenarios?.has_remaining_courses && !scenarios.best_case.achievable && (
        <p className="text-xs text-red-400 mt-2">
          Not reachable with {scenarios.remaining_credit_hours} credit hours left,
          even at top grades. Consider revising the target.
        </p>
      )}
    </div>
  )
}

export function PlanningSummary() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    api.get<DashboardSummary>('/dashboard/summary')
      .then(({ data }) => { if (!cancelled) setSummary(data) })
      .catch(() => { /* leave the section out rather than breaking the page */ })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-400 py-6">
        <Loader2 size={14} className="animate-spin" /> Loading your plan…
      </div>
    )
  }

  if (!summary) return null

  return (
    <div className="space-y-6">
      <div className="grid gap-4 lg:grid-cols-3">
        <GoalProgressCard summary={summary} />

        <div className="glass-card rounded-2xl p-5 lg:col-span-2">
          <div className="flex items-center gap-2 mb-4">
            <TrendingUp size={16} className="text-emerald-400" />
            <h2 className="text-sm font-semibold text-white">GPA trend</h2>
          </div>

          {summary.gpa_trend.length === 0 ? (
            <p className="text-xs text-slate-400">
              No verified grades yet — your trend line appears once grades are in.
            </p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={summary.gpa_trend} margin={{ top: 4, right: 8, bottom: 0, left: -20 }}>
                  <defs>
                    <linearGradient id="cgpaFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#10b981" stopOpacity={0.35} />
                      <stop offset="100%" stopColor="#10b981" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="semester" tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                  <YAxis domain={[0, 4]} tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} axisLine={false} />
                  <Tooltip content={<ChartTooltip />} />
                  <Legend wrapperStyle={{ fontSize: 11, color: '#94a3b8' }} />
                  {summary.target_gpa !== null && (
                    <ReferenceLine
                      y={summary.target_gpa}
                      stroke="#8b5cf6"
                      strokeDasharray="4 4"
                      label={{ value: `target ${summary.target_gpa.toFixed(2)}`, fill: '#8b5cf6', fontSize: 10, position: 'insideTopRight' }}
                    />
                  )}
                  <Area type="monotone" dataKey="cumulative_gpa" name="CGPA" stroke="#10b981" fill="url(#cgpaFill)" strokeWidth={2} />
                  <Area type="monotone" dataKey="gpa" name="Semester GPA" stroke="#38bdf8" fill="transparent" strokeWidth={2} strokeDasharray="4 3" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <NotificationFeed limit={4} />

        <div className="glass-card rounded-2xl p-5">
          <div className="flex items-center justify-between gap-2 mb-3">
            <h2 className="text-sm font-semibold text-white">Where to focus</h2>
            <Link href="/goals" className="text-slate-500 hover:text-emerald-400 transition-colors">
              <ArrowUpRight size={14} />
            </Link>
          </div>

          {summary.top_recommendations.length === 0 ? (
            <p className="text-xs text-slate-400">
              Nothing to flag — every graded course is already at the top of your scale.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {summary.top_recommendations.map((r) => (
                <li key={r.course_id} className="flex items-start gap-3">
                  <span className="shrink-0 w-5 h-5 rounded-lg bg-emerald-500/15 text-emerald-400 text-[11px] font-bold flex items-center justify-center tabular-nums">
                    {r.priority_rank}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm text-white truncate">{r.course_name}</p>
                    <p className="text-xs text-slate-400 tabular-nums">
                      {r.credit_hours} cr at {r.current_letter_grade} — worth{' '}
                      <span className="text-emerald-400">
                        +{r.gpa_delta_if_improved.toFixed(2)}
                      </span>{' '}
                      CGPA if lifted to the top grade
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
