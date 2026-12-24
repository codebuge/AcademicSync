import { test, expect } from '@playwright/test'
import { courseProgress, letterFor, neededOnFinal, upcomingWork, DEFAULT_SCALE } from '../lib/finalGrade'

test('course progress uses only graded parts', () => {
  const quiz = { name: 'Quiz', weight: 10, score: 17, out_of: 20, due: null }
  const midterm = { name: 'Midterm', weight: 30, score: 70, out_of: 100, due: null }
  const final = { name: 'Final', weight: 60, score: null, out_of: 100, due: null }
  const { graded, gradedWeight, average } = courseProgress([quiz, midterm, final])
  expect([gradedWeight, average]).toEqual([40, 73.75])
  expect(neededOnFinal(graded, 80)).toBe(84.2) // 29.5 earned, 50.5 of 60 still needed
  expect(courseProgress([final]).average).toBeNull()
  expect(courseProgress([{ ...final, score: 0 }]).average).toBe(0)
})

test('weights that only nearly reach 100 still finish at 100%', () => {
  const third = { name: 'Third', weight: 33.33, score: 10, out_of: 10, due: null }
  expect(courseProgress([third, third, third])).toMatchObject({ gradedWeight: 99.99, average: 100 })
})

test('letter for a percent', () => {
  expect([letterFor(80, DEFAULT_SCALE), letterFor(79.99, DEFAULT_SCALE), letterFor(12, DEFAULT_SCALE)]).toEqual(['A-', 'B+', 'F'])
})

test('upcoming work is ungraded, dated today or later, soonest first', () => {
  const part = (name: string, due: string | null, score: number | null = null) => ({ name, weight: 10, score, out_of: 10, due })
  const course = (status: string, parts: ReturnType<typeof part>[]) => ({ id: status, course_name: 'Algebra', status, parts })
  const work = upcomingWork([
    course('planned', [part('Later', '2026-03-31'), part('Past', '2026-03-27'), part('Graded', '2026-03-29', 5), part('Undated', null), part('Today', '2026-03-28')]),
    course('dropped', [part('Dropped', '2026-03-29')]),
  ], '2026-03-28')
  expect(work.map((w) => [w.name, w.days])).toEqual([['Today', 0], ['Later', 3]]) // across a clock change
})
