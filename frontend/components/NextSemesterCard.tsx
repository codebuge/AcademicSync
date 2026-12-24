'use client'

import { useEffect, useState } from 'react'
import { ArrowRight, CheckCircle, GraduationCap, Loader2 } from 'lucide-react'
import api from '@/lib/api'
import { useAppStore } from '@/store/useAppStore'
import type { SemesterStatus, User } from '@/types'

/** `courses` is whatever list the page edits: a new one means the answer may have changed. */
export function NextSemesterCard({ courses }: { courses: unknown }) {
  const { user, setUser } = useAppStore()
  const semester = user?.current_semester
  const [status, setStatus] = useState<SemesterStatus | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [moving, setMoving] = useState(false)
  const [movedTo, setMovedTo] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api.get<SemesterStatus>('/users/me/semester')
      .then(({ data }) => { if (!cancelled) { setStatus(data); setError(null) } })
      .catch(() => { if (!cancelled) setError('Could not check your semester. Reload the page to try again.') })
    return () => { cancelled = true }
  }, [courses, semester])

  const move = async () => {
    setMoving(true)
    setError(null)
    try {
      const { data } = await api.patch<User>('/users/me/semester')
      setMovedTo(data.current_semester)
      setUser(data)
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      setError(typeof detail === 'string' ? detail : 'Could not move to the next semester. Please try again.')
    } finally {
      setMoving(false)
      setConfirming(false)
    }
  }

  if (!status && !error) return null

  return (
    <section aria-label="Semester progress" className="glass-panel rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center gap-4">
      <div className="flex items-start gap-3 flex-1 min-w-0">
        <GraduationCap size={20} className="text-emerald-400 shrink-0 mt-0.5" />
        <div className="min-w-0">
          {status && (
            <>
              <h2 className="text-sm font-semibold text-white">
                {status.ready ? `${status.label} is complete` : `Current semester: ${status.label}`}
              </h2>
              <p className="text-xs text-slate-400 mt-1 break-words">
                {!status.ready ? status.reason : confirming
                  ? `Have you entered every ${status.label} course? You can still add or fix marks afterwards.`
                  : `${status.graded_count} ${status.graded_count === 1 ? 'course' : 'courses'} graded. You can move on when every course is in.`}
              </p>
            </>
          )}
          {movedTo !== null && movedTo === semester && (
            <p role="status" className="flex items-center gap-1.5 text-xs text-emerald-400 mt-1">
              <CheckCircle size={13} /> You are now in Semester {movedTo}.
            </p>
          )}
          {error && <p role="alert" className="text-xs text-red-400 mt-1">{error}</p>}
        </div>
      </div>

      {status?.ready && (confirming ? (
        <div className="flex gap-2 shrink-0">
          <button type="button" disabled={moving} onClick={() => setConfirming(false)}
            className="px-4 py-2 rounded-xl text-sm text-slate-300 border border-white/10 hover:bg-white/5 transition-colors disabled:opacity-50">
            Not yet
          </button>
          <button type="button" disabled={moving} onClick={move} autoFocus
            className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 hover:bg-emerald-500/25 transition-colors disabled:opacity-50">
            {moving && <Loader2 size={14} className="animate-spin" />} Yes, move on
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => setConfirming(true)}
          className="shrink-0 flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-sm font-medium bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 hover:bg-emerald-500/25 transition-colors">
          Move to Semester {status.current_semester + 1} <ArrowRight size={14} />
        </button>
      ))}
    </section>
  )
}
