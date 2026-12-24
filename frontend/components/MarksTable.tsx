'use client'

import { useMemo, useState } from 'react'
import { ArrowUpDown, RotateCcw, Trash2 } from 'lucide-react'
import { StatusBadge } from '@/components/StatusBadge'
import type { Mark } from '@/types'

interface MarksTableProps {
  marks: Mark[]
  onDeleteMark?: (markId: string) => void
  /** Links a mark to the earlier attempt it retakes (null clears the link). */
  onSetRetake?: (markId: string, retakeOfMarkId: string | null) => void
}

type SortKey = 'course_name' | 'semester' | 'score' | 'credit_hours' | 'status'

/**
 * Mirrors the backend's _immutability_reason: a self-reported mark stays the
 * student's to correct, but a locked one (semester closed out) or one verified
 * from an official transcript is not. Keeps the delete button from offering an
 * action the API will refuse with a 403.
 */
function isImmutable(mark: Mark): boolean {
  if (mark.status === 'locked') return true
  return mark.status === 'verified' && mark.source === 'transcript'
}


export function MarksTable({ marks, onDeleteMark, onSetRetake }: MarksTableProps) {
  const [sortKey, setSortKey] = useState<SortKey>('course_name')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc')

  const byId = useMemo(() => new Map(marks.map((m) => [m.id, m])), [marks])

  // Attempts that a later retake supersedes. Under the default `replace`
  // policy these no longer count toward CGPA, so the row is dimmed and
  // labelled rather than silently looking like it still counts.
  const supersededIds = useMemo(
    () => new Set(marks.map((m) => m.retake_of_mark_id).filter(Boolean) as string[]),
    [marks],
  )

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  const sorted = [...marks].sort((a, b) => {
    const valA = a[sortKey] ?? ''
    const valB = b[sortKey] ?? ''
    const cmp = valA < valB ? -1 : valA > valB ? 1 : 0
    return sortDir === 'asc' ? cmp : -cmp
  })

  if (marks.length === 0) {
    return (
      <div className="flex items-center justify-center h-32 rounded-xl"
        style={{ background: 'rgba(15,23,42,0.5)', border: '1px dashed var(--border)' }}>
        <p className="text-sm text-slate-400">No marks yet — add your first course above</p>
      </div>
    )
  }

  const HeaderCell = ({ label, sortField }: { label: string; sortField: SortKey }) => (
    <th
      className="text-left py-2.5 px-3 text-xs font-semibold cursor-pointer select-none transition-colors"
      style={{ color: sortKey === sortField ? 'var(--primary)' : 'var(--muted-foreground)', whiteSpace: 'nowrap' }}
      onClick={() => handleSort(sortField)}
    >
      <span className="flex items-center gap-1">
        {label}
        <ArrowUpDown size={12} className="opacity-50" />
      </span>
    </th>
  )

  return (
    <>
      {/* Desktop Table View */}
      <div className="hidden md:block overflow-x-auto rounded-xl" style={{ border: '1px solid rgba(255,255,255,0.1)' }}>
        <table className="w-full text-sm">
          <thead style={{ background: 'rgba(15,23,42,0.5)', borderBottom: '1px solid var(--border)' }}>
            <tr>
              <HeaderCell label="Course" sortField="course_name" />
              <HeaderCell label="Semester" sortField="semester" />
              <HeaderCell label="Score %" sortField="score" />
              <HeaderCell label="Credits" sortField="credit_hours" />
              <th className="text-left py-2.5 px-3 text-xs font-semibold text-slate-400">Grade</th>
              <th className="text-left py-2.5 px-3 text-xs font-semibold text-slate-400">Retake of</th>
              <HeaderCell label="Status" sortField="status" />
              <th className="text-right py-2.5 px-3 text-xs font-semibold text-slate-400">Action</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((mark, i) => {
              const scoreColor = mark.score >= 80 ? '#2dd4bf' : mark.score >= 60 ? '#fbbf24' : '#f87171'
              const superseded = supersededIds.has(mark.id)
              const original = mark.retake_of_mark_id ? byId.get(mark.retake_of_mark_id) : undefined
              return (
                <tr key={mark.id}
                  className={`transition-colors hover:bg-white/[0.02] ${superseded ? 'opacity-50' : ''}`}
                  style={{ borderBottom: i < sorted.length - 1 ? '1px solid var(--border)' : 'none' }}>
                  <td className="py-3 px-3">
                    <p className="font-medium truncate max-w-[180px] text-white">{mark.course_name}</p>
                    <p className="text-xs capitalize text-slate-400">
                      {mark.source}
                      {superseded && (
                        <span className="ml-1.5 text-amber-400">· replaced by a retake</span>
                      )}
                    </p>
                  </td>
                  <td className="py-3 px-3 text-xs text-slate-400">{mark.semester}</td>
                  <td className="py-3 px-3">
                    <span className="font-semibold tabular-nums" style={{ color: scoreColor }}>{mark.score}%</span>
                  </td>
                  <td className="py-3 px-3 text-xs text-slate-400">{mark.credit_hours} cr</td>
                  <td className="py-3 px-3">
                    <span className="font-medium text-xs text-white">{mark.letter_grade || '—'}</span>
                  </td>
                  <td className="py-3 px-3">
                    {onSetRetake ? (
                      <select
                        value={mark.retake_of_mark_id ?? ''}
                        onChange={(e) => onSetRetake(mark.id, e.target.value || null)}
                        className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-xs text-white max-w-[150px] focus:outline-none focus:border-emerald-500/40"
                        aria-label={`Mark ${mark.course_name} as a retake of an earlier attempt`}
                      >
                        <option value="">—</option>
                        {marks
                          // Can't retake yourself, and can't retake the mark
                          // that already retakes you.
                          .filter((o) => o.id !== mark.id && o.retake_of_mark_id !== mark.id)
                          .map((o) => (
                            <option key={o.id} value={o.id}>
                              {o.course_name} ({o.semester})
                            </option>
                          ))}
                      </select>
                    ) : original ? (
                      <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                        <RotateCcw size={11} /> {original.course_name}
                      </span>
                    ) : (
                      <span className="text-xs text-slate-500">—</span>
                    )}
                  </td>
                  <td className="py-3 px-3">
                    <StatusBadge status={mark.status} />
                  </td>
                  <td className="py-3 px-3 text-right">
                    {onDeleteMark && !isImmutable(mark) && (
                      <button
                        onClick={() => onDeleteMark(mark.id)}
                        className="p-1.5 rounded-lg hover:bg-red-500/10 text-muted-foreground hover:text-red-400 transition-colors"
                        title="Delete Mark"
                      >
                        <Trash2 size={14} />
                      </button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Mobile Card View */}
      <div className="block md:hidden space-y-3">
        {sorted.map((mark) => {
          const scoreColor = mark.score >= 80 ? '#2dd4bf' : mark.score >= 60 ? '#fbbf24' : '#f87171'
          const superseded = supersededIds.has(mark.id)
          return (
            <div key={mark.id}
              className={`glass-panel rounded-xl p-4 border ${superseded ? 'opacity-50' : ''}`}
              style={{ borderColor: 'rgba(255,255,255,0.1)' }}>
              <div className="flex justify-between items-start gap-2">
                <div>
                  <p className="font-semibold text-sm text-white truncate max-w-[180px]">{mark.course_name}</p>
                  <p className="text-xs text-slate-400">{mark.semester} · {mark.credit_hours} cr</p>
                  {superseded && (
                    <p className="text-[11px] text-amber-400 mt-0.5">Replaced by a retake</p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={mark.status} />
                  {onDeleteMark && !isImmutable(mark) && (
                    <button
                      onClick={() => onDeleteMark(mark.id)}
                      className="p-1.5 rounded-lg hover:bg-red-500/10 text-muted-foreground hover:text-red-400 transition-colors"
                      title="Delete Mark"
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              </div>
              <div className="flex justify-between items-center mt-3 pt-2 border-t" style={{ borderColor: 'rgba(255,255,255,0.1)' }}>
                <span className="text-[11px] capitalize text-slate-400">Source: {mark.source}</span>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] text-slate-400">Score:</span>
                  <span className="font-bold text-sm" style={{ color: scoreColor }}>{mark.score}%</span>
                  {mark.letter_grade && (
                    <span className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-white font-semibold">{mark.letter_grade}</span>
                  )}
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </>
  )
}

