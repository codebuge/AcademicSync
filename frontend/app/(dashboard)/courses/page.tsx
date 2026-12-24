'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { CheckCircle, Loader2 } from 'lucide-react'
import api from '@/lib/api'
import { CourseMarks, errorText } from '@/components/CourseMarks'
import type { ScaleRow } from '@/lib/finalGrade'
import type { SemesterStatus } from '@/types'
import type { PlannedCourse } from '@/types/academic-planning'

const inputClass =
  'mt-1 w-full rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40'

export default function CourseMarksPage() {
  const [data, setData] = useState<{ courses: PlannedCourse[]; scale: ScaleRow[]; semester: string } | null>(null)
  const [failed, setFailed] = useState(false)
  const [name, setName] = useState('')
  const [credits, setCredits] = useState('3')
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [finished, setFinished] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([
      api.get<PlannedCourse[]>('/planned-courses'),
      api.get<{ rows: ScaleRow[] }>('/grading-scale'),
      api.get<SemesterStatus>('/users/me/semester'),
    ])
      .then(([courses, scale, semester]) => setData({ courses: courses.data, scale: scale.data.rows, semester: semester.data.label }))
      .catch(() => setFailed(true))
  }, [])

  const setCourses = (update: (courses: PlannedCourse[]) => PlannedCourse[]) =>
    setData((prev) => prev && { ...prev, courses: update(prev.courses) })

  const addCourse = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!data) return
    setAdding(true)
    setError(null)
    try {
      const { data: course } = await api.post<PlannedCourse>('/planned-courses', {
        semester: data.semester, course_name: name.trim(), credit_hours: Number(credits),
      })
      setCourses((courses) => [...courses, course])
      setName('')
    } catch (err) {
      setError(errorText(err, 'Could not add that course.'))
    } finally {
      setAdding(false)
    }
  }

  if (failed) return <p role="alert" className="text-sm text-red-400">Could not load your courses. Reload the page to try again.</p>
  if (!data) return <div className="flex justify-center py-20"><Loader2 className="animate-spin text-emerald-400" /></div>

  const isNow = (c: PlannedCourse) => c.semester === data.semester
  const open = data.courses.filter((c) => c.status === 'planned')
  const courses = [...open.filter(isNow), ...open.filter((c) => !isNow(c))]

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Course Marks</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-400">
          Save each quiz, assignment and exam as you get it. You see your grade so far and what you need on the rest, using{' '}
          <Link href="/settings" className="text-emerald-400 hover:underline">your grading scale</Link>.
          Your GPA changes only when you add a finished course to your marks.
        </p>
      </div>

      {finished && (
        <p role="status" className="flex items-center gap-2 text-sm text-emerald-400">
          <CheckCircle size={16} className="shrink-0" />
          <span>{finished} is now in <Link href="/marks" className="underline">your marks</Link>.</span>
        </p>
      )}

      {courses.length === 0 && <p className="text-sm text-slate-300">You have no courses in progress. Add your first one below.</p>}
      {courses.map((c) => (
        <CourseMarks key={c.id} course={c} scale={data.scale} defaultOpen={courses.length === 1}
          onSaved={(saved) => setCourses((list) => list.map((x) => (x.id === saved.id ? saved : x)))}
          onFinished={(done) => { setCourses((list) => list.filter((x) => x.id !== done.id)); setFinished(done.course_name) }} />
      ))}

      <form onSubmit={addCourse} className="glass-panel rounded-2xl p-5">
        <h2 className="text-sm font-semibold text-white">Add a course to {data.semester}</h2>
        <div className="mt-3 grid items-end gap-3 sm:grid-cols-[1fr_8rem_auto]">
          <label className="block text-xs text-slate-400">Course
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Compilers" className={inputClass} />
          </label>
          <label className="block text-xs text-slate-400">Credit hours
            <input type="number" required min="0.5" max="19" step="0.5" value={credits} onChange={(e) => setCredits(e.target.value)} className={inputClass} />
          </label>
          <button type="submit" disabled={adding}
            className="rounded-xl border border-emerald-500/25 bg-emerald-500/15 px-4 py-2 text-sm font-medium text-emerald-300 transition-colors hover:bg-emerald-500/25 disabled:opacity-50">
            {adding ? 'Adding…' : 'Add course'}
          </button>
        </div>
        {error && <p role="alert" className="mt-3 text-sm text-red-400">{error}</p>}
      </form>
    </div>
  )
}
