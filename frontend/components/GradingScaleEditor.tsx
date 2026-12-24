'use client'

import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle, Loader2, Plus, Scale, Trash2 } from 'lucide-react'
import api from '@/lib/api'

interface ScaleResponse {
  rows: { letter_grade: string; min_percent: number; gpa_points: number }[]
  is_default: boolean
}

// Text while editing, so a half-typed "3." isn't rewritten under the cursor.
type EditRow = { letter: string; min: string; points: string }

const toEditRows = (data: ScaleResponse): EditRow[] =>
  data.rows.map((r) => ({
    letter: r.letter_grade, min: String(r.min_percent), points: String(r.gpa_points),
  }))

const inputClass =
  'w-full min-w-0 rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white tabular-nums focus:outline-none focus:border-emerald-500/40'

export function GradingScaleEditor() {
  const [rows, setRows] = useState<EditRow[] | null>(null)
  const [isDefault, setIsDefault] = useState(false)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  useEffect(() => {
    api.get<ScaleResponse>('/grading-scale')
      .then(({ data }) => { setRows(toEditRows(data)); setIsDefault(data.is_default) })
      .catch(() => setMsg({ type: 'error', text: 'Could not load your grading scale. Reload the page to try again.' }))
  }, [])

  const change = (update: (prev: EditRow[]) => EditRow[]) => {
    setRows((prev) => prev && update(prev))
    setMsg(null)
  }
  const setField = (index: number, field: keyof EditRow, value: string) =>
    change((prev) => prev.map((r, i) => (i === index ? { ...r, [field]: value } : r)))

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!rows) return
    setSaving(true)
    setMsg(null)
    try {
      const { data } = await api.put<ScaleResponse>('/grading-scale', {
        rows: rows.map((r) => ({
          letter_grade: r.letter, min_percent: Number(r.min), gpa_points: Number(r.points),
        })),
      })
      setRows(toEditRows(data))
      setIsDefault(data.is_default)
      setMsg({ type: 'success', text: 'Scale saved. Your marks and GPA now use it.' })
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      setMsg({
        type: 'error',
        text: typeof detail === 'string' ? detail : 'Could not save your grading scale. Check each row and try again.',
      })
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="glass-panel rounded-2xl p-6 space-y-5">
      <div className="flex items-center gap-3">
        <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20">
          <Scale size={16} className="text-amber-400" />
        </div>
        <h2 className="text-base font-semibold text-white">Grading Scale</h2>
      </div>

      <p className="text-xs text-slate-400">
        Enter the lowest percent for each grade. A grade runs up to where the next one starts.
        {isDefault && (
          <span className="block mt-1 text-amber-400">
            You have no scale of your own yet, so this is the standard one. Change it to match your university.
          </span>
        )}
      </p>

      {!rows && !msg && <Loader2 size={18} className="animate-spin text-emerald-400" />}

      {rows && (
        <>
          <fieldset disabled={saving} className="space-y-2">
            <div className="grid grid-cols-[1fr_1fr_1fr_2rem] gap-2 text-xs font-medium text-slate-400">
              <span>Grade</span><span>From %</span><span>Points</span>
            </div>
            {rows.map((row, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_1fr_2rem] gap-2 items-center">
                <input
                  value={row.letter} required maxLength={10}
                  aria-label={`Grade, row ${i + 1}`}
                  onChange={(e) => setField(i, 'letter', e.target.value)}
                  className={inputClass}
                />
                <input
                  type="number" value={row.min} required min="0" max="100" step="any"
                  aria-label={`From percent, row ${i + 1}`}
                  onChange={(e) => setField(i, 'min', e.target.value)}
                  className={inputClass}
                />
                <input
                  type="number" value={row.points} required min="0" max="5" step="any"
                  aria-label={`Points, row ${i + 1}`}
                  onChange={(e) => setField(i, 'points', e.target.value)}
                  className={inputClass}
                />
                <button
                  type="button" disabled={rows.length === 1}
                  onClick={() => change((prev) => prev.filter((_, j) => j !== i))}
                  aria-label={`Delete row ${i + 1}${row.letter ? `, grade ${row.letter}` : ''}`}
                  className="p-2 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-40"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </fieldset>

          <div className="flex items-center justify-between gap-3 flex-wrap">
            <button
              type="button" disabled={saving || rows.length >= 30}
              onClick={() => change((prev) => [...prev, { letter: '', min: '', points: '' }])}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm text-slate-300 border border-white/10 hover:bg-white/5 transition-colors disabled:opacity-50"
            >
              <Plus size={14} /> Add grade
            </button>
            <button
              type="submit" disabled={saving}
              className="flex items-center gap-2 px-5 py-2 rounded-xl text-sm font-medium bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 hover:bg-emerald-500/25 transition-colors disabled:opacity-50"
            >
              {saving ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle size={14} />}
              Save scale
            </button>
          </div>
        </>
      )}

      {msg && (
        <p
          role={msg.type === 'error' ? 'alert' : 'status'}
          className={`flex items-center gap-2 text-sm ${msg.type === 'success' ? 'text-emerald-400' : 'text-red-400'}`}
        >
          {msg.type === 'success' ? <CheckCircle size={14} /> : <AlertCircle size={14} />}
          {msg.text}
        </p>
      )}
    </form>
  )
}
