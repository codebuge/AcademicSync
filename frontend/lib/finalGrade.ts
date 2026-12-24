export interface ScaleRow { letter_grade: string; min_percent: number }

/** Same as DEFAULT_SCALE in backend/app/services/calculations.py. */
export const DEFAULT_SCALE: (ScaleRow & { gpa_points: number })[] = [
  { letter_grade: 'A', min_percent: 91, gpa_points: 4 }, { letter_grade: 'A-', min_percent: 80, gpa_points: 3.66 },
  { letter_grade: 'B+', min_percent: 75, gpa_points: 3.3 }, { letter_grade: 'B', min_percent: 71, gpa_points: 3 }, { letter_grade: 'B-', min_percent: 68, gpa_points: 2.66 },
  { letter_grade: 'C+', min_percent: 64, gpa_points: 2.33 }, { letter_grade: 'C', min_percent: 61, gpa_points: 2 }, { letter_grade: 'C-', min_percent: 58, gpa_points: 1.66 },
  { letter_grade: 'D+', min_percent: 54, gpa_points: 1.33 }, { letter_grade: 'D', min_percent: 50, gpa_points: 1 },
]

export interface Part { weight: number; score: number }

/**
 * Lowest final-exam percent that reaches `target` overall. The final carries
 * whatever weight the other parts leave. Rounded up, so scoring exactly this is enough.
 */
export function neededOnFinal(parts: Part[], target: number): number {
  const finalWeight = 100 - parts.reduce((sum, p) => sum + p.weight, 0)
  const earned = parts.reduce((sum, p) => sum + p.weight * p.score, 0) / 100
  return Math.ceil(((target - earned) / finalWeight) * 1000 - 1e-6) / 10
}

export interface CoursePart { name: string; weight: number; score: number | null; out_of: number; due: string | null }

/** The graded parts of a course in percent, their total weight, and the average over them (null if none). */
export function courseProgress(parts: CoursePart[]) {
  const graded = parts.flatMap((p) => (p.score === null ? [] : [{ weight: p.weight, score: (p.score / p.out_of) * 100 }]))
  const gradedWeight = Math.round(graded.reduce((sum, p) => sum + p.weight, 0) * 100) / 100
  const points = graded.reduce((sum, p) => sum + p.weight * p.score, 0)
  return { graded, gradedWeight, average: gradedWeight ? Math.min(100, Math.round((points / gradedWeight) * 100) / 100) : null }
}

/** Ungraded work dated `today` (YYYY-MM-DD) or later, soonest first. */
export function upcomingWork(courses: { id: string; course_name: string; status: string; parts: CoursePart[] }[], today: string) {
  return courses.filter((c) => c.status === 'planned')
    .flatMap((c) => c.parts.flatMap((p) => (p.score === null && p.due && p.due >= today
      ? [{ courseId: c.id, course: c.course_name, name: p.name, weight: p.weight, due: p.due, days: (Date.parse(p.due) - Date.parse(today)) / 86_400_000 }]
      : [])))
    .sort((a, b) => a.due.localeCompare(b.due))
}

export const letterFor = (percent: number, scale: ScaleRow[]) =>
  scale.filter((row) => row.min_percent !== null && percent >= row.min_percent)
    .sort((a, b) => b.min_percent - a.min_percent)[0]?.letter_grade ?? 'F'
