'use client'

import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { neededOnFinal, type ScaleRow } from '@/lib/finalGrade'

type EditPart = { name: string; weight: string; score: string }

const inputClass =
  'w-full min-w-0 rounded-xl bg-white/5 border border-white/10 px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-500/40'
const inRange = (text: string) => text !== '' && Number(text) >= 0 && Number(text) <= 100

export function FinalGradeCalculator({ scale }: { scale: ScaleRow[] }) {
  const [parts, setParts] = useState<EditPart[]>([
    { name: 'Assignments', weight: '20', score: '' },
    { name: 'Quizzes', weight: '10', score: '' },
    { name: 'Midterm', weight: '30', score: '' },
  ])
  const setField = (index: number, field: keyof EditPart, value: string) =>
    setParts((prev) => prev.map((p, i) => (i === index ? { ...p, [field]: value } : p)))

  const finalWeight = Math.round((100 - parts.reduce((sum, p) => sum + Number(p.weight), 0)) * 100) / 100
  const problem = !parts.every((p) => inRange(p.weight)) ? 'Each weight must be between 0 and 100.'
    : finalWeight <= 0 ? 'The weights add up to 100% or more, which leaves nothing for the final exam.'
    : parts.some((p) => p.score !== '' && !inRange(p.score)) ? 'Each score must be between 0 and 100.'
    : parts.some((p) => p.score === '') ? 'Enter a score for every row, or delete rows you do not have.'
    : null
  const numbers = parts.map((p) => ({ weight: Number(p.weight), score: Number(p.score) }))
  // Everyone reaches the 0% grade, so it says nothing about the final.
  const targets = scale.filter((row) => row.min_percent > 0).sort((a, b) => b.min_percent - a.min_percent)

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="space-y-3">
        <div className="grid grid-cols-[1.6fr_1fr_1fr_2rem] gap-2 text-xs font-medium text-slate-400">
          <span>Graded so far</span><span>Weight %</span><span>Score %</span>
        </div>
        {parts.map((part, i) => (
          <div key={i} className="grid grid-cols-[1.6fr_1fr_1fr_2rem] gap-2 items-center">
            <input value={part.name} maxLength={40} aria-label={`Name, row ${i + 1}`} placeholder="Project"
              onChange={(e) => setField(i, 'name', e.target.value)} className={inputClass} />
            <input type="number" min="0" max="100" step="any" value={part.weight} aria-label={`Weight, row ${i + 1}`}
              onChange={(e) => setField(i, 'weight', e.target.value)} className={inputClass} />
            <input type="number" min="0" max="100" step="any" value={part.score} aria-label={`Score, row ${i + 1}`}
              onChange={(e) => setField(i, 'score', e.target.value)} className={inputClass} />
            <button type="button" onClick={() => setParts((prev) => prev.filter((_, j) => j !== i))}
              aria-label={`Delete row ${i + 1}${part.name ? `, ${part.name}` : ''}`}
              className="p-2 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors">
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        <button type="button" disabled={parts.length >= 15}
          onClick={() => setParts((prev) => [...prev, { name: '', weight: '', score: '' }])}
          className="flex items-center gap-1.5 text-xs font-semibold text-emerald-400 hover:text-emerald-300 transition-colors disabled:opacity-50">
          <Plus size={14} /> Add row
        </button>
        {finalWeight > 0 && (
          <p className="text-sm text-slate-300">
            Your final exam counts for <strong className="text-white">{finalWeight}%</strong>.
          </p>
        )}
      </div>

      <div aria-live="polite">
        {problem ? <p className="text-sm text-slate-400">{problem}</p> : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-xs text-slate-400 border-b border-white/10">
                <th scope="col" className="text-left font-medium pb-2">For this grade</th>
                <th scope="col" className="text-right font-medium pb-2">You need on the final</th>
              </tr>
            </thead>
            <tbody>
              {targets.map((row) => {
                const needed = neededOnFinal(numbers, row.min_percent)
                return (
                  <tr key={row.letter_grade} className="border-b border-white/5 last:border-0">
                    <td className="py-2 text-white">
                      {row.letter_grade} <span className="text-xs text-slate-400">({row.min_percent}% overall)</span>
                    </td>
                    <td className={`py-2 text-right tabular-nums ${needed > 100 ? 'text-slate-400' : 'text-emerald-400 font-semibold'}`}>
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
  )
}
