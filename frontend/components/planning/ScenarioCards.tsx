'use client'

import { AlertTriangle, CheckCircle2, Info, TrendingUp } from 'lucide-react'
import type { ProjectionScenarios, ScenarioResult } from '@/types/academic-planning'
import { getGpaColor } from '@/lib/utils'

const CARDS: { key: keyof Pick<ProjectionScenarios, 'best_case' | 'expected_case' | 'worst_case'>; label: string; blurb: string; accent: string }[] = [
  { key: 'best_case', label: 'Best case', blurb: 'Top grades in every remaining course', accent: '#10b981' },
  { key: 'expected_case', label: 'Expected case', blurb: 'Your own historical average', accent: '#8b5cf6' },
  { key: 'worst_case', label: 'Worst case', blurb: 'Minimum passing grades throughout', accent: '#f59e0b' },
]

function ScenarioCard({
  label, blurb, accent, scenario, targetGpa, hasRemaining,
}: {
  label: string
  blurb: string
  accent: string
  scenario: ScenarioResult
  targetGpa: number
  hasRemaining: boolean
}) {
  const meetsTarget = scenario.projected_gpa >= targetGpa

  return (
    <div className="glass-card rounded-2xl p-5">
      <div className="flex items-start justify-between mb-3">
        <div>
          <p className="text-sm font-semibold text-white">{label}</p>
          <p className="text-xs text-slate-400 mt-0.5">{blurb}</p>
        </div>
        <div className="p-2 rounded-xl shrink-0" style={{ background: `${accent}18` }}>
          <TrendingUp size={16} style={{ color: accent }} />
        </div>
      </div>

      <p className={`text-3xl font-bold tabular-nums ${getGpaColor(scenario.projected_gpa)}`}>
        {scenario.projected_gpa.toFixed(2)}
      </p>
      <p className="text-xs text-slate-400 mt-1">
        projected, assuming {scenario.assumed_grade_points.toFixed(2)} grade points
      </p>

      <div className="mt-4 pt-3 border-t border-white/10 space-y-2">
        {/*
          Each state is rendered from an explicit flag, never inferred from a
          number being zero or null — matching how the API reports them.
        */}
        {scenario.already_exceeded ? (
          <p className="flex items-start gap-2 text-xs text-emerald-400">
            <CheckCircle2 size={14} className="shrink-0 mt-0.5" />
            <span>Target already secured — even a weak finish stays above it.</span>
          </p>
        ) : !hasRemaining ? (
          <p className="flex items-start gap-2 text-xs text-slate-400">
            <Info size={14} className="shrink-0 mt-0.5" />
            <span>No courses planned yet, so there&apos;s nothing left to require.</span>
          </p>
        ) : !scenario.achievable ? (
          <p className="flex items-start gap-2 text-xs text-red-400">
            <AlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span>Not reachable with the credit hours you have left, even at top grades.</span>
          </p>
        ) : scenario.required_avg_grade_points !== null ? (
          <p className="text-xs text-slate-300">
            Needs an average of{' '}
            <strong className="text-white tabular-nums">
              {scenario.required_avg_grade_points.toFixed(2)}
            </strong>{' '}
            grade points across your remaining credit hours.
          </p>
        ) : null}

        {hasRemaining && !scenario.already_exceeded && (
          <p className={`text-xs ${meetsTarget ? 'text-emerald-400' : 'text-amber-400'}`}>
            {meetsTarget
              ? `On track for your ${targetGpa.toFixed(2)} target.`
              : `Lands below your ${targetGpa.toFixed(2)} target.`}
          </p>
        )}
      </div>
    </div>
  )
}

export function ScenarioCards({ scenarios }: { scenarios: ProjectionScenarios }) {
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mb-3 text-xs text-slate-400">
        <span>
          Current <strong className="text-white tabular-nums">{scenarios.current_gpa.toFixed(2)}</strong>
        </span>
        <span>
          Target <strong className="text-white tabular-nums">{scenarios.target_gpa.toFixed(2)}</strong>
        </span>
        <span>
          Completed{' '}
          <strong className="text-white tabular-nums">{scenarios.completed_credit_hours}</strong> cr
        </span>
        <span>
          Remaining{' '}
          <strong className="text-white tabular-nums">{scenarios.remaining_credit_hours}</strong> cr
        </span>
      </div>

      {!scenarios.has_remaining_courses && (
        <div className="glass-panel rounded-xl px-4 py-3 mb-3 text-xs text-amber-400 flex items-start gap-2">
          <Info size={14} className="shrink-0 mt-0.5" />
          <span>
            Remaining credit hours come from your planned courses. Add some in the
            Planner to see meaningful projections.
          </span>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {CARDS.map(({ key, label, blurb, accent }) => (
          <ScenarioCard
            key={key}
            label={label}
            blurb={blurb}
            accent={accent}
            scenario={scenarios[key]}
            targetGpa={scenarios.target_gpa}
            hasRemaining={scenarios.has_remaining_courses}
          />
        ))}
      </div>
    </div>
  )
}
