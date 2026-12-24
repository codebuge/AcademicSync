'use client'

import { useState } from 'react'
import { Check, Loader2, Plus, Trash2 } from 'lucide-react'
import api from '@/lib/api'
import { courseProgress, letterFor, neededOnFinal, type CoursePart, type ScaleRow } from '@/lib/finalGrade'
import type { PlannedCourse } from '@/types/academic-planning'

type Row = { name: string; weight: string; score: string; out_of: string; due: string }

const NUMBER_FIELDS = [
  { field: 'weight', label: 'Counts for %', spoken: 'Counts for, percent' },
  { field: 'score', label: 'Score', spoken: 'Score' },
  { field: 'out_of', label: 'Out of', spoken: 'Out of' },
] as const

const STARTER: Row[] = ['Assignments', 'Quizzes', 'Midterm', 'Final exam']
  .map((name) => ({ name, weight: '', score: '', out_of: '100', due: '' }))
const toRows = (parts: CoursePart[]): Row[] => parts.length
  ? parts.map((p) => ({ name: p.name, weight: String(p.weight), score: p.score === null ? '' : String(p.score), out_of: String(p.out_of), due: p.due ?? '' }))
  : STARTER
const toParts = (rows: Row[]): CoursePart[] => rows.map((r) => ({
  name: r.name.trim(), weight: Number(r.weight), score: r.score === '' ? null : Number(r.score), out_of: Number(r.out_of), due: r.due || null,
}))

function findProblem(parts: CoursePart[]) {
  if (parts.some((p) => !p.name)) return 'Give every row a name.'
  if (parts.some((p) => !(p.weight > 0 && p.weight <= 100))) return 'Enter what each row counts for, in percent. Delete rows your course does not have.'
  if (parts.some((p) => !(p.out_of > 0 && p.out_of <= 10000))) return '“Out of” must be more than 0.'
  if (parts.some((p) => p.score !== null && !(p.score >= 0 && p.score <= p.out_of))) return 'A score must be between 0 and its “out of” number.'
  if (parts.reduce((sum, p) => sum + p.weight, 0) > 100.05) return 'The weights add up to more than 100%.'
  return null
}

export const errorText = (err: unknown, fallback: string) => {
  const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
  return typeof detail === 'string' ? detail : fallback
}

const inputClass =
  'w-full min-w-0 rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40'
const buttonClass =
  'inline-flex items-center gap-2 rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 text-sm font-medium px-4 py-2 hover:bg-emerald-500/25 transition-colors disabled:opacity-50'
const gridClass = 'grid grid-cols-[1fr_1fr_1fr_2rem] sm:grid-cols-[1.6fr_9rem_1fr_1fr_1fr_2rem] gap-2 items-center'

interface CourseMarksProps {
  course: PlannedCourse
  scale: ScaleRow[]
  defaultOpen: boolean
  onSaved: (course: PlannedCourse) => void
  onFinished: (course: PlannedCourse) => void
}

/** One course: its graded parts, the grade so far, and what the rest must bring. */
export function CourseMarks({ course, scale, defaultOpen, onSaved, onFinished }: CourseMarksProps) {
  const [rows, setRows] = useState(() => toRows(course.parts))
  const [open, setOpen] = useState(defaultOpen)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const edit = (next: Row[]) => { setRows(next); setDirty(true); setError(null) }
  const setField = (index: number, field: keyof Row, value: string) =>
    edit(rows.map((r, i) => (i === index ? { ...r, [field]: value } : r)))

  const parts = toParts(rows)
  const problem = findProblem(parts)
  const { graded, gradedWeight, average } = courseProgress(problem ? course.parts : parts)
  const left = Math.round((100 - gradedWeight) * 100) / 100
  const finished = left <= 0.1 // 33.3 three times is a full course
  const unlisted = Math.round((100 - parts.reduce((sum, p) => sum + p.weight, 0)) * 100) / 100
  const waiting = parts.filter((p) => p.score === null)
  const rest = waiting.length === 1 && unlisted <= 0.1 ? waiting[0].name : 'what is left'
  const targets = scale.filter((row) => row.min_percent > 0).sort((a, b) => b.min_percent - a.min_percent)

  const run = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true)
    setError(null)
    try { await action() } catch (err) { setError(errorText(err, fallback)) } finally { setBusy(false) }
  }
  const save = (e: React.FormEvent) => {
    e.preventDefault()
    if (problem) { setError(problem); return }
    run(async () => {
      const { data } = await api.patch<PlannedCourse>(`/planned-courses/${course.id}`, { parts })
      setDirty(false)
      onSaved(data)
    }, 'Could not save. Your changes are still here, so please try again.')
  }
  const finish = () => run(async () => {
    await api.post(`/planned-courses/${course.id}/complete`, { score: average })
    onFinished(course)
  }, 'Could not add this course to your marks.')

  return (
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)} className="glass-card rounded-2xl">
      <summary className="flex cursor-pointer items-center justify-between gap-4 p-5">
        <span className="min-w-0">
          <span className="block truncate text-base font-semibold text-white">{course.course_name}</span>
          <span className="block text-xs text-slate-400">
            {course.semester} · {course.credit_hours} credits{dirty && <span className="text-amber-300"> · Not saved</span>}
          </span>
        </span>
        <span className="shrink-0 text-right">
          {average === null ? <span className="text-sm text-slate-400">No scores yet</span> : (
            <>
              <span className="block text-xl font-bold tabular-nums text-white">{average}% <span className="text-emerald-400">{letterFor(average, scale)}</span></span>
              <span className="block text-xs text-slate-400">{finished ? 'final grade' : `${gradedWeight}% of the course graded`}</span>
            </>
          )}
        </span>
      </summary>

      <div className="grid gap-6 border-t border-white/10 p-5 lg:grid-cols-[2fr_1fr]">
        <form onSubmit={save} noValidate className="space-y-3">
          <fieldset disabled={busy} className="min-w-0 space-y-3">
            <div className={`${gridClass} hidden! sm:grid! text-xs font-medium text-slate-400`} aria-hidden="true">
              <span>Name</span><span>Date</span>{NUMBER_FIELDS.map((f) => <span key={f.field}>{f.label}</span>)}
            </div>
            {rows.map((row, i) => (
              <div key={i} className={`${gridClass} border-b border-white/5 pb-3 sm:border-0 sm:pb-0`}>
                <input value={row.name} maxLength={40} placeholder="Quiz 1" aria-label={`Name, row ${i + 1}`}
                  onChange={(e) => setField(i, 'name', e.target.value)} className={`${inputClass} col-span-2 sm:col-span-1`} />
                <input type="date" max="2100-12-31" value={row.due} aria-label={`Date, row ${i + 1}`}
                  onChange={(e) => setField(i, 'due', e.target.value)} className={`${inputClass} col-span-2 px-2! [color-scheme:dark] sm:col-span-1`} />
                {NUMBER_FIELDS.map(({ field, label, spoken }) => (
                  <label key={field} className="text-xs text-slate-400">
                    <span className="sm:hidden" aria-hidden="true">{label}</span>
                    <input type="number" min="0" step="any" value={row[field]} placeholder="–" aria-label={`${spoken}, row ${i + 1}`}
                      onChange={(e) => setField(i, field, e.target.value)} className={inputClass} />
                  </label>
                ))}
                <button type="button" onClick={() => edit(rows.filter((_, j) => j !== i))} aria-label={`Delete row ${i + 1}, ${row.name}`}
                  className="rounded-lg p-2 self-end text-slate-500 transition-colors hover:bg-red-500/10 hover:text-red-400">
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <button type="button" disabled={rows.length >= 30} onClick={() => edit([...rows, { name: '', weight: '', score: '', out_of: '100', due: '' }])}
              className="flex items-center gap-1.5 text-xs font-semibold text-emerald-400 transition-colors hover:text-emerald-300 disabled:opacity-50">
              <Plus size={14} /> Add row
            </button>
          </fieldset>
          <p className="text-xs text-slate-400">
            Leave the score empty until you get it. Add a date to be reminded 3 days before and the day before.
            {!problem && unlisted > 0.1 && ` ${unlisted}% of the course is not listed yet.`}
          </p>
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          <button type="submit" disabled={busy || !dirty} className={buttonClass}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : !dirty && course.parts.length > 0 && <Check size={14} />}
            {!dirty && course.parts.length > 0 ? 'Saved' : 'Save marks'}
          </button>
        </form>

        <div aria-live="polite">
          {dirty && problem ? <p className="text-sm text-slate-400">{problem}</p>
            : average === null ? <p className="text-sm text-slate-400">Add what each part counts for and your first score to see where you stand.</p>
            : finished ? (
              <div className="space-y-3">
                <p className="text-sm text-slate-300">Everything is graded. Add this course to your marks so it counts in your GPA.</p>
                <button type="button" disabled={busy || dirty} onClick={finish} className={buttonClass}>Add to my marks</button>
                {dirty && <p className="text-xs text-slate-400">Save your marks first.</p>}
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-white/10 text-xs text-slate-400">
                    <th scope="col" className="pb-2 text-left font-medium">To finish with</th>
                    <th scope="col" className="pb-2 text-right font-medium">You need on {rest} ({left}%)</th>
                  </tr>
                </thead>
                <tbody>
                  {targets.map((row) => {
                    const needed = neededOnFinal(graded, row.min_percent)
                    return (
                      <tr key={row.letter_grade} className="border-b border-white/5 last:border-0">
                        <td className="py-2 text-white">{row.letter_grade} <span className="text-xs text-slate-400">({row.min_percent}%)</span></td>
                        <td className={`py-2 text-right tabular-nums ${needed > 100 ? 'text-slate-400' : 'font-semibold text-emerald-400'}`}>
                          {needed > 100 ? 'Out of reach' : needed <= 0 ? 'Already yours' : `${needed}%`}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
        </div>
      </div>
    </details>
  )
}
