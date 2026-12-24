'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertCircle, FlaskConical, Loader2, Save, Trash2 } from 'lucide-react'
import api from '@/lib/api'
import { getGpaColor } from '@/lib/utils'
import type {
  PlannedCourse, SavedPlan, SimulationResult,
} from '@/types/academic-planning'
import { SELECTABLE_GRADES } from '@/types/academic-planning'

export default function SimulatorPage() {
  const [courses, setCourses] = useState<PlannedCourse[]>([])
  const [grades, setGrades] = useState<Record<string, string>>({})
  const [result, setResult] = useState<SimulationResult | null>(null)
  const [plans, setPlans] = useState<SavedPlan[]>([])
  const [loading, setLoading] = useState(true)
  const [simulating, setSimulating] = useState(false)
  const [planName, setPlanName] = useState('')
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const [coursesRes, plansRes] = await Promise.all([
        api.get<PlannedCourse[]>('/planned-courses'),
        api.get<SavedPlan[]>('/plans'),
      ])
      setCourses(coursesRes.data.filter((c) => c.status === 'planned'))
      setPlans(plansRes.data)
    } catch {
      setError('Could not load your planner data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const chosen = useMemo(
    () => Object.fromEntries(Object.entries(grades).filter(([, g]) => g)),
    [grades],
  )

  // Re-simulate whenever a grade changes. Stateless on the server, so there's
  // nothing to clean up and nothing is persisted.
  useEffect(() => {
    if (Object.keys(chosen).length === 0) { setResult(null); return }
    let cancelled = false
    setSimulating(true)
    api.post<SimulationResult>('/simulate', { hypothetical_grades: chosen })
      .then(({ data }) => { if (!cancelled) { setResult(data); setError(null) } })
      .catch((err: any) => {
        if (!cancelled) setError(err?.response?.data?.detail ?? 'Simulation failed.')
      })
      .finally(() => { if (!cancelled) setSimulating(false) })
    return () => { cancelled = true }
  }, [chosen])

  const savePlan = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    try {
      const { data } = await api.post<SavedPlan>('/plans', {
        name: planName.trim(),
        hypothetical_grades: chosen,
      })
      setPlans((prev) => [data, ...prev])
      setPlanName('')
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? 'Could not save that plan.')
    }
  }

  const deletePlan = async (id: string) => {
    try {
      await api.delete(`/plans/${id}`)
      setPlans((prev) => prev.filter((p) => p.id !== id))
    } catch {
      setError('Could not delete that plan.')
    }
  }

  const loadPlan = (plan: SavedPlan) => setGrades({ ...plan.scenario })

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
        <h1 className="text-xl font-bold text-white">What-If Simulator</h1>
        <p className="text-sm text-slate-400 mt-1">
          Try hypothetical grades on your planned courses. Nothing here is saved
          to your marks.
        </p>
      </div>

      {error && (
        <div className="glass-panel rounded-xl px-4 py-3 text-sm text-red-400 flex items-start gap-2">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {courses.length === 0 ? (
        <div className="glass-card rounded-2xl p-6 text-sm text-slate-400">
          You have no planned courses to simulate. Add some in the Planner first.
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="space-y-6">
            <div className="glass-card rounded-2xl p-5">
              <div className="flex items-center gap-2 mb-4">
                <FlaskConical size={16} className="text-purple-400" />
                <h2 className="text-sm font-semibold text-white">Hypothetical grades</h2>
              </div>

              <ul className="space-y-2">
                {courses.map((c) => (
                  <li key={c.id} className="flex items-center gap-3">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-white truncate">{c.course_name}</p>
                      <p className="text-xs text-slate-400 tabular-nums">
                        {c.semester} · {c.credit_hours} cr
                      </p>
                    </div>
                    <select
                      value={grades[c.id] ?? ''}
                      onChange={(e) =>
                        setGrades((prev) => ({ ...prev, [c.id]: e.target.value }))
                      }
                      className="shrink-0 rounded-xl bg-white/5 border border-white/10 px-3 py-1.5 text-sm text-white focus:outline-none focus:border-emerald-500/40"
                      aria-label={`Hypothetical grade for ${c.course_name}`}
                    >
                      <option value="">—</option>
                      {SELECTABLE_GRADES.map((g) => <option key={g} value={g}>{g}</option>)}
                    </select>
                  </li>
                ))}
              </ul>
            </div>

            <div className="glass-card rounded-2xl p-5">
              <h2 className="text-sm font-semibold text-white mb-4">Result</h2>
              {simulating ? (
                <p className="flex items-center gap-2 text-sm text-slate-400">
                  <Loader2 size={14} className="animate-spin" /> Recomputing…
                </p>
              ) : result ? (
                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <p className="text-xs text-slate-400">Current CGPA</p>
                    <p className={`text-2xl font-bold tabular-nums ${getGpaColor(result.current_gpa)}`}>
                      {result.current_gpa.toFixed(2)}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-slate-400">Projected</p>
                    <p className={`text-2xl font-bold tabular-nums ${getGpaColor(result.projected_gpa)}`}>
                      {result.projected_gpa.toFixed(2)}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-slate-400">Change</p>
                    <p className={`text-2xl font-bold tabular-nums ${
                      result.delta_from_current >= 0 ? 'text-emerald-400' : 'text-red-400'
                    }`}>
                      {result.delta_from_current >= 0 ? '+' : ''}
                      {result.delta_from_current.toFixed(2)}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="text-sm text-slate-400">
                  Pick a grade above to see the effect.
                </p>
              )}

              {result && result.courses.length > 0 && (
                <form onSubmit={savePlan} className="mt-5 pt-4 border-t border-white/10 flex flex-wrap gap-2">
                  <input
                    type="text" required placeholder="Name this plan"
                    value={planName} onChange={(e) => setPlanName(e.target.value)}
                    className="flex-1 min-w-[160px] rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-2 rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 text-sm font-medium px-4 py-2 hover:bg-emerald-500/25 transition-colors"
                  >
                    <Save size={14} /> Save plan
                  </button>
                </form>
              )}
            </div>
          </div>

          {/* Side-by-side comparison of saved plans */}
          <div className="glass-card rounded-2xl p-5 h-fit">
            <h2 className="text-sm font-semibold text-white mb-3">Saved plans</h2>
            {plans.length === 0 ? (
              <p className="text-xs text-slate-400">
                Save a scenario to compare it against another.
              </p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-xs text-slate-400 border-b border-white/10">
                    <th className="text-left font-medium pb-2">Plan</th>
                    <th className="text-right font-medium pb-2">Projected</th>
                    <th className="pb-2" />
                  </tr>
                </thead>
                <tbody>
                  {plans.map((p) => (
                    <tr key={p.id} className="border-b border-white/5 last:border-0">
                      <td className="py-2.5">
                        <button
                          onClick={() => loadPlan(p)}
                          className="text-left text-white hover:text-emerald-400 transition-colors"
                          title="Load this scenario"
                        >
                          {p.name}
                        </button>
                        <p className="text-[11px] text-slate-500 tabular-nums">
                          {Object.keys(p.scenario).length} course
                          {Object.keys(p.scenario).length === 1 ? '' : 's'}
                        </p>
                      </td>
                      <td className={`py-2.5 text-right font-semibold tabular-nums ${
                        p.projected_gpa !== null ? getGpaColor(p.projected_gpa) : 'text-slate-400'
                      }`}>
                        {p.projected_gpa !== null ? p.projected_gpa.toFixed(2) : '—'}
                      </td>
                      <td className="py-2.5 text-right">
                        <button
                          onClick={() => deletePlan(p.id)}
                          className="p-1 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                          aria-label={`Delete plan ${p.name}`}
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
