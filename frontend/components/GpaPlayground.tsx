'use client'

import { useState } from 'react'
import { DEFAULT_SCALE } from '@/lib/finalGrade'

const PAST = [2.66, 3.05, 3.2]
const COURSES = [
  { name: 'Operating Systems', credits: 4, score: 84 },
  { name: 'Computer Networks', credits: 3, score: 76 },
  { name: 'Software Engineering', credits: 3, score: 92 },
  { name: 'Numerical Methods', credits: 3, score: 69 },
]
const CREDITS = COURSES.reduce((sum, c) => sum + c.credits, 0)

// Chart positions in percent, so the labels can sit on top of the stretched SVG.
const COLUMNS = [12, 36, 60, 84]
const top = (gpa: number) => 90 - (gpa / 4) * 74

const gradeFor = (score: number) =>
  DEFAULT_SCALE.find((row) => score >= row.min_percent) ?? { letter_grade: 'F', gpa_points: 0 }

/** Home page demo: four sample courses whose scores move the GPA line. `children` is the headline. */
export function GpaPlayground({ children }: { children: React.ReactNode }) {
  const [scores, setScores] = useState(COURSES.map((c) => c.score))
  const gpa = COURSES.reduce((sum, c, i) => sum + gradeFor(scores[i]).gpa_points * c.credits, 0) / CREDITS

  const points = [[-4, top(2.4)], ...[...PAST, gpa].map((g, i) => [COLUMNS[i], top(g)])]
  const line = points.slice(1).reduce((d, [x, y], i) => {
    const [px, py] = points[i]
    const mid = (px + x) / 2
    return `${d}C${mid} ${py} ${mid} ${y} ${x} ${y}`
  }, `M${points[0].join(' ')}`)

  return (
    <>
      <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 pt-28 sm:px-8 lg:grid-cols-[1.25fr_1fr] lg:gap-16 lg:pt-32">
        <div>{children}</div>

        <fieldset className="min-w-0 rounded-2xl border border-slate-600/70! bg-[#182232] p-5 sm:p-6">
          <legend className="sr-only">Sample semester</legend>
          <p className="text-lg font-semibold text-white">Try it: drag a score</p>
          <p className="text-sm text-slate-400">Sample courses on a common grading scale.</p>
          <div className="mt-5 space-y-4">
            {COURSES.map((c, i) => (
              <label key={c.name} className="block">
                <span className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="truncate text-slate-200">{c.name}</span>
                  <span className="shrink-0 tabular-nums text-slate-400">
                    {scores[i]}% <strong className="ml-1 inline-block w-6 text-right text-base text-white">{gradeFor(scores[i]).letter_grade}</strong>
                  </span>
                </span>
                <input type="range" min="40" max="100" value={scores[i]}
                  aria-valuetext={`${scores[i]} percent, grade ${gradeFor(scores[i]).letter_grade}`}
                  onChange={(e) => setScores(scores.map((s, j) => (j === i ? Number(e.target.value) : s)))}
                  className="mt-1 h-6 w-full cursor-pointer accent-emerald-400" />
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      <div className="relative mt-6 h-72 overflow-hidden sm:h-96 lg:-mt-2">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" fill="none" aria-hidden="true" className="absolute inset-0 h-full w-full">
          <defs>
            <linearGradient id="home-curve" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="100" y2="0">
              <stop stopColor="#34d399" stopOpacity="0" />
              <stop offset=".35" stopColor="#34d399" />
            </linearGradient>
          </defs>
          {COLUMNS.map((x) => (
            <path key={x} d={`M${x} 8V90`} stroke="#334155" strokeWidth="1.5" strokeDasharray="2 10" vectorEffect="non-scaling-stroke" />
          ))}
          <path d={line} stroke="url(#home-curve)" strokeLinecap="round" vectorEffect="non-scaling-stroke"
            className="home-curve [stroke-width:22px] sm:[stroke-width:34px]" />
        </svg>
        {COLUMNS.map((x, i) => (
          <span key={x} className="absolute bottom-1 -translate-x-1/2 whitespace-nowrap text-xs text-slate-400 sm:text-sm" style={{ left: `${x}%` }}>
            <span className="hidden sm:inline">Semester</span><span className="sm:hidden">Sem</span> {i + 1}
          </span>
        ))}
        <output className={`home-curve absolute -translate-x-1/2 text-center ${gpa < 2 ? '-translate-y-full pb-5 sm:pb-7' : 'pt-6 sm:pt-8'}`} style={{ left: `${COLUMNS[3]}%`, top: `${top(gpa)}%` }}>
          <span className="block text-4xl font-extrabold tabular-nums leading-none tracking-tight text-white sm:text-6xl">{gpa.toFixed(2)}</span>
          <span className="mt-1 block whitespace-nowrap text-xs text-slate-300 sm:text-sm">semester GPA</span>
        </output>
      </div>
    </>
  )
}
