'use client'

import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, Loader2, Sparkles, Target, Trash2 } from 'lucide-react'
import api from '@/lib/api'
import { getGpaColor } from '@/lib/utils'
import { ScenarioCards } from '@/components/planning/ScenarioCards'
import type {
  AcademicGoal, CoachAdvice, ProjectionScenarios,
} from '@/types/academic-planning'

export default function GoalsPage() {
  const [goals, setGoals] = useState<AcademicGoal[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [scenarios, setScenarios] = useState<ProjectionScenarios | null>(null)
  const [coach, setCoach] = useState<CoachAdvice | null>(null)
  const [loading, setLoading] = useState(true)
  const [projecting, setProjecting] = useState(false)
  const [coaching, setCoaching] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [targetGpa, setTargetGpa] = useState('3.50')
  const [targetType, setTargetType] = useState<'cumulative' | 'semester'>('cumulative')
  const [targetSemester, setTargetSemester] = useState('')
  const [saving, setSaving] = useState(false)

  const loadGoals = useCallback(async () => {
    try {
      const { data } = await api.get<AcademicGoal[]>('/goals')
      setGoals(data)
      setActiveId((prev) => prev ?? data[0]?.id ?? null)
    } catch {
      setError('Could not load your goals.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadGoals() }, [loadGoals])

  useEffect(() => {
    if (!activeId) { setScenarios(null); return }
    let cancelled = false
    setProjecting(true)
    api.post<ProjectionScenarios>(`/goals/${activeId}/projection`)
      .then(({ data }) => { if (!cancelled) setScenarios(data) })
      .catch(() => { if (!cancelled) setError('Could not compute projections.') })
      .finally(() => { if (!cancelled) setProjecting(false) })
    return () => { cancelled = true }
  }, [activeId])

  const createGoal = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSaving(true)
    try {
      const { data } = await api.post<AcademicGoal>('/goals', {
        target_gpa: Number(targetGpa),
        target_type: targetType,
        target_semester: targetType === 'semester' ? targetSemester.trim() || null : null,
      })
      setGoals((prev) => [data, ...prev])
      setActiveId(data.id)
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? 'Could not save that goal.')
    } finally {
      setSaving(false)
    }
  }

  const removeGoal = async (id: string) => {
    try {
      await api.delete(`/goals/${id}`)
      setGoals((prev) => prev.filter((g) => g.id !== id))
      setActiveId((prev) => (prev === id ? null : prev))
      setCoach(null)
    } catch {
      setError('Could not delete that goal.')
    }
  }

  const askCoach = async () => {
    if (!activeId) return
    setCoaching(true)
    setCoach(null)
    try {
      const { data } = await api.post<CoachAdvice>('/coach/advice', { goal_id: activeId })
      setCoach(data)
    } catch {
      setError('Could not reach the coach.')
    } finally {
      setCoaching(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="animate-spin text-emerald-400" />
      </div>
    )
  }

  return (
    <div className="space-y-6 max-w-6xl">
      <div>
        <h1 className="text-xl font-bold text-white">Goals</h1>
        <p className="text-sm text-slate-400 mt-1">
          Set a target GPA and see what it actually takes to get there.
        </p>
      </div>

      {error && (
        <div className="glass-panel rounded-xl px-4 py-3 text-sm text-red-400 flex items-start gap-2">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        {/* Goal form + list */}
        <div className="space-y-4">
          <form onSubmit={createGoal} className="glass-card rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Target size={16} className="text-emerald-400" />
              <h2 className="text-sm font-semibold text-white">New goal</h2>
            </div>

            <label className="block">
              <span className="text-xs text-slate-400">Target GPA</span>
              <input
                type="number" step="0.01" min="0.01" max="4" required
                value={targetGpa}
                onChange={(e) => setTargetGpa(e.target.value)}
                className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white tabular-nums focus:outline-none focus:border-emerald-500/40"
              />
            </label>

            <label className="block">
              <span className="text-xs text-slate-400">Applies to</span>
              <select
                value={targetType}
                onChange={(e) => setTargetType(e.target.value as 'cumulative' | 'semester')}
                className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
              >
                <option value="cumulative">Cumulative (CGPA)</option>
                <option value="semester">A single semester</option>
              </select>
            </label>

            {targetType === 'semester' && (
              <label className="block">
                <span className="text-xs text-slate-400">Semester</span>
                <input
                  type="text" required placeholder="Fall 2025"
                  value={targetSemester}
                  onChange={(e) => setTargetSemester(e.target.value)}
                  className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
                />
              </label>
            )}

            <button
              type="submit" disabled={saving}
              className="w-full rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 text-sm font-medium py-2.5 hover:bg-emerald-500/25 transition-colors disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Set goal'}
            </button>
          </form>

          <div className="glass-card rounded-2xl p-5">
            <h2 className="text-sm font-semibold text-white mb-3">Your goals</h2>
            {goals.length === 0 ? (
              <p className="text-xs text-slate-400">No goals yet.</p>
            ) : (
              <ul className="space-y-2">
                {goals.map((g) => (
                  <li key={g.id}>
                    <div
                      className={`flex items-center gap-2 rounded-xl px-3 py-2 border transition-colors ${
                        g.id === activeId
                          ? 'bg-emerald-500/12 border-emerald-500/25'
                          : 'border-white/10 hover:bg-white/5'
                      }`}
                    >
                      <button
                        onClick={() => setActiveId(g.id)}
                        className="flex-1 text-left min-w-0"
                      >
                        <span className={`text-sm font-semibold tabular-nums ${getGpaColor(g.target_gpa)}`}>
                          {g.target_gpa.toFixed(2)}
                        </span>
                        <span className="text-xs text-slate-400 ml-2 capitalize">
                          {g.target_type}
                          {g.target_semester ? ` · ${g.target_semester}` : ''}
                        </span>
                      </button>
                      <button
                        onClick={() => removeGoal(g.id)}
                        className="p-1 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                        aria-label={`Delete ${g.target_gpa} goal`}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Scenarios + coach */}
        <div className="space-y-6">
          {projecting ? (
            <div className="flex items-center gap-2 text-sm text-slate-400">
              <Loader2 size={16} className="animate-spin" /> Computing projections…
            </div>
          ) : scenarios ? (
            <ScenarioCards scenarios={scenarios} />
          ) : (
            <div className="glass-card rounded-2xl p-6 text-sm text-slate-400">
              Set or select a goal to see best, expected and worst-case projections.
            </div>
          )}

          {activeId && (
            <div className="glass-card rounded-2xl p-5">
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="flex items-center gap-2">
                  <Sparkles size={16} className="text-purple-400" />
                  <h2 className="text-sm font-semibold text-white">AI Coach</h2>
                </div>
                <button
                  onClick={askCoach} disabled={coaching}
                  className="rounded-xl bg-purple-500/15 border border-purple-500/25 text-purple-300 text-xs font-medium px-3 py-1.5 hover:bg-purple-500/25 transition-colors disabled:opacity-50"
                >
                  {coaching ? 'Thinking…' : 'Get advice'}
                </button>
              </div>

              {coach && (
                <>
                  {coach.source_validated && coach.advice.length > 0 ? (
                    <ul className="space-y-2">
                      {coach.advice.map((line, i) => (
                        <li key={i} className="text-sm text-slate-200 flex gap-2">
                          <span className="text-purple-400">•</span>
                          <span>{line}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    /*
                      The coach failed closed. Show the engine's own numbers
                      rather than unvalidated prose — never a sentence
                      containing a figure the engine didn't produce.
                    */
                    <p className="text-xs text-amber-400 mb-3 flex items-start gap-2">
                      <AlertCircle size={14} className="shrink-0 mt-0.5" />
                      <span>
                        Narration unavailable, so here are the numbers straight from
                        the calculator instead.
                      </span>
                    </p>
                  )}

                  {coach.recommendations.length > 0 && (
                    <ul className="mt-4 space-y-2 border-t border-white/10 pt-3">
                      {coach.recommendations.map((r) => (
                        <li key={r.course_id} className="text-xs text-slate-300">
                          <strong className="text-white">{r.course_name}</strong>{' '}
                          <span className="text-slate-400">
                            ({r.credit_hours} cr, {r.current_letter_grade}) — lifting this
                            to the top grade adds{' '}
                            <span className="tabular-nums text-emerald-400">
                              {r.gpa_delta_if_improved.toFixed(2)}
                            </span>{' '}
                            to your CGPA
                            {r.points_needed_for_goal !== null && (
                              <>
                                , and it&apos;s{' '}
                                <span className="tabular-nums text-amber-400">
                                  {r.points_needed_for_goal.toFixed(2)}
                                </span>{' '}
                                grade points below what your goal needs
                              </>
                            )}
                            .
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
