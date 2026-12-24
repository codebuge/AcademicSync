'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertCircle, CalendarPlus, Loader2, Trash2 } from 'lucide-react'
import api from '@/lib/api'
import { useAppStore } from '@/store/useAppStore'
import { NextSemesterCard } from '@/components/NextSemesterCard'
import { SemesterLoadBadge } from '@/components/planning/SemesterLoadBadge'
import type {
  LoadAssessment, PlannedCourse,
} from '@/types/academic-planning'
import { SELECTABLE_GRADES } from '@/types/academic-planning'

export default function PlannerPage() {
  const { user } = useAppStore()
  const [courses, setCourses] = useState<PlannedCourse[]>([])
  const [loads, setLoads] = useState<Record<string, LoadAssessment>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [semester, setSemester] = useState(`Semester ${user?.current_semester ?? 1}`)
  const [courseName, setCourseName] = useState('')
  const [creditHours, setCreditHours] = useState('3')
  const [gradeMin, setGradeMin] = useState('')
  const [gradeMax, setGradeMax] = useState('')
  const [grading, setGrading] = useState<{ id: string; score: string } | null>(null)

  const load = useCallback(async () => {
    try {
      const { data } = await api.get<PlannedCourse[]>('/planned-courses')
      setCourses(data)
    } catch {
      setError('Could not load your planned courses.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const semesters = useMemo(
    () => Array.from(new Set(courses.map((c) => c.semester)))
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true })),
    [courses],
  )

  // One load assessment per semester present in the list.
  useEffect(() => {
    if (semesters.length === 0) { setLoads({}); return }
    let cancelled = false
    Promise.all(
      semesters.map((s) =>
        api.get<LoadAssessment>('/planned-courses/load', { params: { semester: s } })
          .then(({ data }) => [s, data] as const)
          .catch(() => null),
      ),
    ).then((results) => {
      if (cancelled) return
      const next: Record<string, LoadAssessment> = {}
      for (const r of results) if (r) next[r[0]] = r[1]
      setLoads(next)
    })
    return () => { cancelled = true }
  }, [semesters])

  const addCourse = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSaving(true)
    try {
      const { data } = await api.post<PlannedCourse>('/planned-courses', {
        semester: semester.trim(),
        course_name: courseName.trim(),
        credit_hours: Number(creditHours),
        expected_grade_min: gradeMin || null,
        expected_grade_max: gradeMax || null,
      })
      setCourses((prev) => [...prev, data])
      setCourseName('')
      setGradeMin('')
      setGradeMax('')
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? 'Could not add that course.')
    } finally {
      setSaving(false)
    }
  }

  const removeCourse = async ({ id, course_name, parts }: PlannedCourse) => {
    if (parts.length && !window.confirm(`Remove ${course_name} and the course marks you saved for it?`)) return
    try {
      await api.delete(`/planned-courses/${id}`)
      setCourses((prev) => prev.filter((c) => c.id !== id))
    } catch {
      setError('Could not remove that course.')
    }
  }

  const setStatus = async (id: string, status: PlannedCourse['status']) => {
    try {
      const { data } = await api.patch<PlannedCourse>(`/planned-courses/${id}`, { status })
      setCourses((prev) => prev.map((c) => (c.id === id ? data : c)))
    } catch {
      setError('Could not update that course.')
    }
  }

  const saveGrade = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!grading) return
    setError(null)
    setSaving(true)
    try {
      await api.post(`/planned-courses/${grading.id}/complete`, { score: Number(grading.score) })
      setCourses((prev) => prev.map((c) => (c.id === grading.id ? { ...c, status: 'converted_to_real' } : c)))
      setGrading(null)
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      setError(typeof detail === 'string' ? detail : 'Could not save that grade.')
    } finally {
      setSaving(false)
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
        <h1 className="text-xl font-bold text-white">Semester Planner</h1>
        <p className="text-sm text-slate-400 mt-1">
          Courses you intend to take. These drive your GPA projections. When a
          course ends, enter its grade here to move it to your marks.
        </p>
      </div>

      {error && (
        <div className="glass-panel rounded-xl px-4 py-3 text-sm text-red-400 flex items-start gap-2">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <NextSemesterCard courses={courses} />

      <form onSubmit={addCourse} className="glass-card rounded-2xl p-5">
        <div className="flex items-center gap-2 mb-4">
          <CalendarPlus size={16} className="text-emerald-400" />
          <h2 className="text-sm font-semibold text-white">Add a planned course</h2>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="block">
            <span className="text-xs text-slate-400">Semester</span>
            <input
              type="text" required placeholder="Semester 4"
              value={semester} onChange={(e) => setSemester(e.target.value)}
              className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
            />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Course</span>
            <input
              type="text" required placeholder="Compilers"
              value={courseName} onChange={(e) => setCourseName(e.target.value)}
              className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
            />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Credit hours</span>
            <input
              type="number" step="0.5" min="0.5" max="19" required
              value={creditHours} onChange={(e) => setCreditHours(e.target.value)}
              className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white tabular-nums focus:outline-none focus:border-emerald-500/40"
            />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Expected (low)</span>
            <select
              value={gradeMin} onChange={(e) => setGradeMin(e.target.value)}
              className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
            >
              <option value="">—</option>
              {SELECTABLE_GRADES.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Expected (high)</span>
            <select
              value={gradeMax} onChange={(e) => setGradeMax(e.target.value)}
              className="mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40"
            >
              <option value="">—</option>
              {SELECTABLE_GRADES.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </label>
        </div>

        <button
          type="submit" disabled={saving}
          className="mt-4 rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 text-sm font-medium px-4 py-2 hover:bg-emerald-500/25 transition-colors disabled:opacity-50"
        >
          {saving ? 'Adding…' : 'Add course'}
        </button>
      </form>

      {semesters.length === 0 ? (
        <div className="glass-card rounded-2xl p-6 text-sm text-slate-400">
          No planned courses yet. Add some above — your goal projections need them
          to know how many credit hours you have left.
        </div>
      ) : (
        semesters.map((s) => {
          const semesterCourses = courses.filter((c) => c.semester === s)
          return (
            <div key={s} className="glass-card rounded-2xl p-5">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <h2 className="text-sm font-semibold text-white">{s}</h2>
                {loads[s] && <SemesterLoadBadge load={loads[s]} />}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-sm min-w-[520px]">
                  <thead>
                    <tr className="text-xs text-slate-400 border-b border-white/10">
                      <th className="text-left font-medium pb-2">Course</th>
                      <th className="text-right font-medium pb-2">Credits</th>
                      <th className="text-left font-medium pb-2 pl-4">Expected</th>
                      <th className="text-left font-medium pb-2 pl-4">Status</th>
                      <th className="pb-2" />
                    </tr>
                  </thead>
                  <tbody>
                    {semesterCourses.map((c) => (
                      <tr key={c.id} className="border-b border-white/5 last:border-0">
                        <td className="py-2.5 text-white">{c.course_name}</td>
                        <td className="py-2.5 text-right text-slate-300 tabular-nums">
                          {c.credit_hours}
                        </td>
                        <td className="py-2.5 pl-4 text-slate-400">
                          {c.expected_grade_min || c.expected_grade_max
                            ? `${c.expected_grade_min ?? '?'} – ${c.expected_grade_max ?? '?'}`
                            : '—'}
                        </td>
                        <td className="py-2.5 pl-4">
                          {c.status === 'converted_to_real' ? (
                            <span className="text-xs text-emerald-400">Taken</span>
                          ) : grading?.id === c.id ? (
                            <form onSubmit={saveGrade} className="flex items-center gap-2">
                              <input
                                type="number" required min="0" max="100" step="any" autoFocus placeholder="Score %"
                                aria-label={`Score for ${c.course_name}, in percent`}
                                value={grading.score}
                                onChange={(e) => setGrading({ id: c.id, score: e.target.value })}
                                className="w-24 rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-xs text-white focus:outline-none focus:border-emerald-500/40"
                              />
                              <button type="submit" disabled={saving} className="text-xs font-medium text-emerald-400 hover:underline disabled:opacity-50">Save</button>
                              <button type="button" onClick={() => setGrading(null)} className="text-xs text-slate-400 hover:underline">Cancel</button>
                            </form>
                          ) : (
                          <div className="flex items-center gap-3">
                          <select
                            aria-label={`Status of ${c.course_name}`}
                            value={c.status}
                            onChange={(e) => setStatus(c.id, e.target.value as PlannedCourse['status'])}
                            className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-xs text-white focus:outline-none focus:border-emerald-500/40"
                          >
                            <option value="planned">Planned</option>
                            <option value="dropped">Dropped</option>
                          </select>
                          {c.status === 'planned' && (
                            <button type="button" onClick={() => setGrading({ id: c.id, score: '' })}
                              className="text-xs font-medium text-emerald-400 hover:underline whitespace-nowrap">
                              Enter grade
                            </button>
                          )}
                          </div>
                          )}
                        </td>
                        <td className="py-2.5 text-right">
                          <button
                            onClick={() => removeCourse(c)}
                            className="p-1 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                            aria-label={`Remove ${c.course_name}`}
                          >
                            <Trash2 size={14} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )
        })
      )}
    </div>
  )
}
