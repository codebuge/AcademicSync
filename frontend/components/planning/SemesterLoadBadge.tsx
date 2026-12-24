'use client'

import { Info } from 'lucide-react'
import type { LoadAssessment } from '@/types/academic-planning'

const STYLES: Record<string, string> = {
  heavy: 'bg-red-500/10 text-red-400 border-red-500/20',
  balanced: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
  light: 'bg-blue-500/10 text-blue-400 border-blue-500/20',
}

export function SemesterLoadBadge({ load }: { load: LoadAssessment }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span
        className={`text-[11px] px-2 py-0.5 rounded-full border font-medium capitalize ${
          STYLES[load.flag] ?? STYLES.balanced
        }`}
      >
        {load.flag}
      </span>
      <span className="text-xs text-slate-400 tabular-nums">
        {load.planned_credit_hours} cr across {load.course_count}{' '}
        {load.course_count === 1 ? 'course' : 'courses'}
      </span>
      <span className="text-xs text-slate-500 tabular-nums">
        vs {load.baseline_credit_hours} cr typical
      </span>
      {/*
        Never present an estimated baseline as if it were the student's own
        history — the API flags it, so the UI says so.
      */}
      {load.baseline_is_estimated && (
        <span
          className="inline-flex items-center gap-1 text-[11px] text-amber-400"
          title="You have no completed semesters yet, so this compares against a default full load rather than your own history."
        >
          <Info size={12} />
          estimated baseline
        </span>
      )}
    </div>
  )
}
