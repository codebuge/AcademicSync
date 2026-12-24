'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { ArrowDownRight, ArrowUpRight, Award, BookOpen, FileText, Plus, Search, Target, TrendingUp } from 'lucide-react'
import api from '@/lib/api'
import { useAppStore } from '@/store/useAppStore'
import { StatusBadge } from '@/components/StatusBadge'
import { NotificationFeed } from '@/components/planning/NotificationFeed'
import {
  Counter, GlassyDashboard, GpaLineChart, Legend, Meter, Metric, Panel, RingChart,
} from '@/components/ui/glassy-dashboard'
import type { Mark } from '@/types'
import { upcomingWork } from '@/lib/finalGrade'
import type { DashboardSummary, GpaHistoryComparison, PlannedCourse } from '@/types/academic-planning'

/** Saves courses typed into the public calculator before the student signed up. */
async function saveCalculatorDraft() {
  const stored = sessionStorage.getItem('try_gpa_draft')
  if (!stored) return
  try {
    const draft = JSON.parse(stored)
    if (Array.isArray(draft?.courses)) {
      await Promise.all(draft.courses.map((course: unknown) => api.post('/marks', course)))
    }
  } catch (e) {
    console.error('Failed to ingest draft courses:', e)
  } finally {
    sessionStorage.removeItem('try_gpa_draft')
  }
}

const GRADE_GROUPS = [
  { label: 'A range', tone: 'teal', match: /^A[+-]?$/ },
  { label: 'B range', tone: 'violet', match: /^B[+-]?$/ },
  { label: 'C range', tone: 'ochre', match: /^C[+-]?$/ },
  { label: 'D and F', tone: 'coral', match: /^(D[+-]?|F)$/ },
  { label: 'Other', tone: 'ink', match: /^(?!([A-D][+-]?|F)$)/ },
] as const

function groupGrades(distribution: Record<string, number>) {
  return GRADE_GROUPS.map(({ label, tone, match }) => ({
    label, tone,
    count: Object.entries(distribution).reduce((sum, [letter, n]) => sum + (match.test(letter) ? n : 0), 0),
  })).filter((group) => group.count > 0)
}

function RecentMarks({ marks }: { marks: Mark[] }) {
  const [query, setQuery] = useState('')
  const term = query.trim().toLowerCase()
  const shown = marks
    .filter((m) => `${m.course_name} ${m.semester}`.toLowerCase().includes(term))
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 6)

  return (
    <Panel title="Recent marks" span={12} action={
      <div className="flex items-center gap-3">
        <label className="gd-search">
          <Search size={14} aria-hidden="true" />
          <input type="search" aria-label="Search marks" placeholder="Search marks" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <Link href="/marks" className="gd-link">View all</Link>
      </div>
    }>
      {shown.length === 0 ? (
        <p className="gd-note">{marks.length === 0 ? 'No marks yet. Add your first one to see your GPA.' : 'No marks match your search.'}</p>
      ) : (
        <div className="gd-table">
          <table>
            <thead><tr><th scope="col">Course</th><th scope="col" className="gd-optional">Semester</th><th scope="col">Score</th><th scope="col">Grade</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {shown.map((m) => (
                <tr key={m.id}>
                  <td>{m.course_name}</td><td className="gd-optional">{m.semester}</td><td>{m.score}%</td>
                  <td>{m.letter_grade ?? '—'}</td><td><StatusBadge status={m.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}

function GoalPanel({ summary }: { summary: DashboardSummary }) {
  const { target_gpa: target, scenarios } = summary
  const action = <Link href="/goals" className="gd-link">{target === null ? 'Set a goal' : 'Open goals'}</Link>
  if (target === null) {
    return (
      <Panel title="Goal progress" span={4} action={action}>
        <p className="gd-note">Set a target GPA to see what it takes to reach it.</p>
      </Panel>
    )
  }
  const progress = summary.goal_progress_percent ?? 0
  return (
    <Panel title="Goal progress" span={4} action={action}>
      <Meter label="Progress toward your target GPA" percent={progress} />
      <p className="gd-note mt-2">
        <strong className="text-white">{summary.current_cgpa.toFixed(2)}</strong> of {target.toFixed(2)} target
      </p>
      {summary.projected_graduation_gpa !== null && (
        <p className="gd-note mt-3">
          If you keep your current average: <strong className="text-white">{summary.projected_graduation_gpa.toFixed(2)}</strong>
        </p>
      )}
      {scenarios?.has_remaining_courses && (
        <p className="gd-note mt-1">
          {scenarios.best_case.achievable
            ? <>With top grades in your planned courses: <strong className="text-white">{scenarios.best_case.projected_gpa.toFixed(2)}</strong></>
            : `Not reachable with ${scenarios.remaining_credit_hours} credit hours left, even at top grades. Consider a new target.`}
        </p>
      )}
    </Panel>
  )
}

function ComingUp({ courses }: { courses: PlannedCourse[] }) {
  const today = new Date().toLocaleDateString('en-CA') // YYYY-MM-DD, in the student's own time zone
  const work = upcomingWork(courses, today).slice(0, 5)
  if (work.length === 0) return null
  return (
    <Panel title="Coming up" span={12} action={<Link href="/courses" className="gd-link">Course marks</Link>}>
      <ol className="grid gap-3">
        {work.map((w, i) => (
          <li key={`${w.courseId}-${i}`} className="flex items-baseline justify-between gap-4">
            <span className="min-w-0">
              <strong className="block truncate">{w.name}</strong>
              <span className="gd-note">{w.course}, {w.weight}% of the grade</span>
            </span>
            <span className="shrink-0 text-right">
              <strong className="block">{w.days === 0 ? 'Today' : w.days === 1 ? 'Tomorrow' : `In ${w.days} days`}</strong>
              <span className="gd-note">
                {new Date(w.due).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </Panel>
  )
}

interface DashboardData { summary: DashboardSummary; history: GpaHistoryComparison; marks: Mark[]; courses: PlannedCourse[] }

export default function DashboardPage() {
  const { user } = useAppStore()
  const [data, setData] = useState<DashboardData | null>(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(async () => {
    try {
      await saveCalculatorDraft()
      const [summary, history, marks, courses] = await Promise.all([
        api.get<DashboardSummary>('/dashboard/summary'),
        api.get<GpaHistoryComparison>('/gpa/history'),
        api.get<Mark[]>('/marks'),
        api.get<PlannedCourse[]>('/planned-courses'),
      ])
      setData({ summary: summary.data, history: history.data, marks: marks.data, courses: courses.data })
    } catch {
      setFailed(true)
    }
  }, [])

  useEffect(() => { load() }, [load])

  if (failed) {
    return (
      <div role="alert" className="glass-panel p-8 text-center text-sm text-slate-300">
        <p>We could not load your dashboard. Your marks are safe.</p>
        <button type="button" onClick={() => { setFailed(false); load() }} className="glass-button mt-4 px-5 py-2">Try again</button>
      </div>
    )
  }

  if (!data) {
    return (
      <div role="status" aria-label="Loading your dashboard" className="flex items-center justify-center h-64">
        <div className="w-8 h-8 rounded-full border-2 animate-spin border-slate-700 border-t-emerald-400" />
      </div>
    )
  }

  const { summary, history, marks, courses } = data
  const { semesters } = history
  const latest = semesters.at(-1)
  const previous = semesters.at(-2)
  const change = latest && previous ? latest.cumulative_gpa - previous.cumulative_gpa : null
  const semesterNumber = user?.current_semester ?? 1
  const firstName = user?.full_name?.split(' ')[0]

  return (
    <GlassyDashboard>
      <header className="gd-head">
        <div>
          <h1>Welcome back{firstName ? `, ${firstName}` : ''}</h1>
          <p>Your grades, goals and what needs your attention.</p>
        </div>
        <div className="gd-actions">
          <Link href="/marks" className="gd-button" data-primary><Plus size={15} /> Add mark</Link>
          {semesterNumber >= 2 && <Link href="/transcript" className="gd-button"><FileText size={15} /> Upload transcript</Link>}
        </div>
      </header>

      <div className="gd-grid">
        <Panel title="Cumulative GPA" span={5} action={<Link href="/analysis" className="gd-link">View analysis</Link>}>
          <p className="gd-big">{latest ? <Counter value={summary.current_cgpa} decimals={2} /> : '—'}</p>
          <p className="gd-note mt-3 mb-5 flex flex-wrap items-center gap-2">
            {change === null ? (latest ? 'Your trend appears after your second semester.' : 'Add your first mark to see your CGPA.') : (
              <>
                <span className="gd-delta" data-tone={change < 0 ? 'coral' : 'teal'}>
                  {change < 0 ? <ArrowDownRight size={12} aria-hidden="true" /> : <ArrowUpRight size={12} aria-hidden="true" />}
                  {change < 0 ? '−' : '+'}{Math.abs(change).toFixed(2)}
                </span>
                since {previous?.semester}
              </>
            )}
          </p>
          <dl className="gd-streams">
            <div><dt>Semester</dt><dd>{semesterNumber}</dd></div>
            <div><dt>Credits</dt><dd>{summary.total_credit_hours}</dd></div>
            <div><dt>Target</dt><dd>{summary.target_gpa?.toFixed(2) ?? 'Not set'}</dd></div>
          </dl>
        </Panel>

        <div className="gd-metrics" data-span={7}>
          <Metric title="Latest GPA" icon={<TrendingUp size={14} />} note={latest?.semester ?? 'No graded semester yet'} featured>
            {latest ? <Counter value={latest.gpa} decimals={2} /> : '—'}
          </Metric>
          <Metric title="Verified credits" icon={<Award size={14} />} note={`across ${semesters.length} ${semesters.length === 1 ? 'semester' : 'semesters'}`}>
            <Counter value={summary.total_credit_hours} />
          </Metric>
          <Metric title="Courses" icon={<BookOpen size={14} />} note="in your record">
            <Counter value={marks.length} />
          </Metric>
          <Metric title="Goal progress" icon={<Target size={14} />} note={summary.target_gpa === null ? 'No goal set' : `toward ${summary.target_gpa.toFixed(2)}`}>
            {summary.goal_progress_percent === null ? '—' : <><Counter value={summary.goal_progress_percent} />%</>}
          </Metric>
        </div>

        <ComingUp courses={courses} />

        <Panel title="GPA trend" span={8} action={semesters.length > 0 && (
          <Legend entries={[
            { label: 'CGPA', tone: 'teal' }, { label: 'Semester GPA', tone: 'coral' },
            ...(summary.target_gpa === null ? [] : [{ label: 'Target', tone: 'violet' as const }]),
          ]} />
        )}>
          {semesters.length > 0
            ? <GpaLineChart points={semesters} target={summary.target_gpa} />
            : <p className="gd-note">Your trend line appears once you have verified grades.</p>}
        </Panel>

        <Panel title="Grade mix" span={4}>
          {semesters.length > 0
            ? <RingChart segments={groupGrades(history.grade_distribution)} unit="courses" />
            : <p className="gd-note">Your grades by letter will show here.</p>}
        </Panel>

        <GoalPanel summary={summary} />

        <Panel title="Where to focus" span={8} action={<Link href="/goals" className="gd-link">See advice</Link>}>
          {summary.top_recommendations.length === 0 ? (
            <p className="gd-note">{semesters.length === 0
              ? 'Add marks to see which courses affect your GPA most.'
              : 'Nothing to flag. Every graded course is already at the top of your scale.'}</p>
          ) : (
            <ol className="grid gap-3">
              {summary.top_recommendations.map((r) => (
                <li key={r.course_id} className="flex items-baseline justify-between gap-4">
                  <span className="min-w-0">
                    <strong className="block truncate">{r.course_name}</strong>
                    <span className="gd-note">{r.credit_hours} credits, grade {r.current_letter_grade}</span>
                  </span>
                  <span className="gd-note shrink-0">
                    up to <span className="gd-delta" data-tone="teal">+{r.gpa_delta_if_improved.toFixed(2)}</span> CGPA
                  </span>
                </li>
              ))}
            </ol>
          )}
        </Panel>

        <RecentMarks marks={marks} />
        <div data-gd-enter><NotificationFeed limit={4} /></div>
      </div>
    </GlassyDashboard>
  )
}
