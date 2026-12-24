'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ArrowLeft, Loader2, Printer } from 'lucide-react'
import api from '@/lib/api'
import type { Mark } from '@/types'
import type { GpaHistoryComparison } from '@/types/academic-planning'

interface ReportData {
  history: GpaHistoryComparison
  marks: Mark[]
  /** Its totals leave out attempts that a retake replaced. */
  record: { full_name: string | null; cgpa: number; total_credit_hours: number; course_count: number }
}

const cell = 'px-2 py-1.5 text-left'
const number = 'px-2 py-1.5 text-right tabular-nums'
const headRow = 'border-b-2 border-slate-800! text-xs text-slate-600'
const row = 'break-inside-avoid border-b border-slate-200!'

/** Printable grade report. Outside the (dashboard) layout, whose fixed height would cut printing off after one page. */
export default function ReportPage() {
  const [data, setData] = useState<ReportData | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    Promise.all([
      api.get<GpaHistoryComparison>('/gpa/history'),
      api.get<Mark[]>('/marks'),
      api.get<ReportData['record']>('/export', { params: { format: 'json' } }),
    ])
      .then(([history, marks, record]) => {
        setData({ history: history.data, marks: marks.data, record: record.data })
        document.title = `Grade report${record.data.full_name ? ` - ${record.data.full_name}` : ''}` // the PDF's file name
      })
      .catch(() => setFailed(true))
  }, [])

  const confirmed = data?.marks.filter((m) => m.status === 'verified' || m.status === 'locked') ?? []
  const left = (data?.marks.length ?? 0) - confirmed.length
  const retaken = new Set(confirmed.map((m) => m.retake_of_mark_id))

  return (
    <div className="min-h-screen bg-slate-200 text-slate-900 sm:p-8 print:bg-white print:p-0">
      <div className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-3 p-4 sm:px-0 sm:pt-0 print:hidden">
        <Link href="/marks" className="inline-flex items-center gap-2 text-sm font-medium text-slate-700 hover:underline">
          <ArrowLeft size={16} aria-hidden="true" /> Back to marks
        </Link>
        {confirmed.length > 0 && (
          <button type="button" onClick={() => window.print()}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-emerald-800">
            <Printer size={16} aria-hidden="true" /> Save as PDF or print
          </button>
        )}
        {left > 0 && (
          <p className="w-full text-sm text-slate-700">
            {left === 1 ? '1 course is' : `${left} courses are`} left out because {left === 1 ? 'its grade is' : 'their grades are'} not confirmed yet.
          </p>
        )}
      </div>

      <main className="mx-auto max-w-3xl bg-white p-5 sm:rounded-xl sm:p-10 print:max-w-none print:rounded-none print:p-0">
        {failed ? <p role="alert">Could not load your grades. Reload the page to try again.</p>
          : !data ? <Loader2 className="mx-auto animate-spin text-emerald-700" aria-label="Loading your report" />
          : confirmed.length === 0 ? <p>You have no confirmed grades yet. Add your marks first, then come back for your report.</p>
          : (
            <>
              <header className="flex flex-wrap items-end justify-between gap-6 border-b-2 border-emerald-700! pb-5">
                <div>
                  <h1 className="text-3xl font-bold tracking-tight">Grade report</h1>
                  {data.record.full_name && <p className="mt-1 font-semibold"><bdi>{data.record.full_name}</bdi></p>}
                  <p className="text-sm text-slate-700">
                    {new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}
                  </p>
                </div>
                <dl className="flex gap-8">
                  <div><dt className="text-xs text-slate-600">CGPA</dt><dd className="text-3xl font-bold tabular-nums">{data.record.cgpa.toFixed(2)}</dd></div>
                  <div><dt className="text-xs text-slate-600">Credit hours</dt><dd className="text-3xl font-bold tabular-nums">{data.record.total_credit_hours}</dd></div>
                </dl>
              </header>

              <h2 className="mt-8 mb-2 break-after-avoid text-lg font-bold">Semesters</h2>
              <table className="w-full text-sm">
                <thead>
                  <tr className={headRow}>
                    <th scope="col" className={cell}>Semester</th><th scope="col" className={number}>Courses</th>
                    <th scope="col" className={number}>Credits</th><th scope="col" className={number}>GPA</th><th scope="col" className={number}>CGPA</th>
                  </tr>
                </thead>
                <tbody>
                  {data.history.semesters.map((s) => (
                    <tr key={s.semester} className={row}>
                      <td className={cell}>{s.semester}</td><td className={number}>{s.course_count}</td><td className={number}>{s.credit_hours}</td>
                      <td className={number}>{s.gpa.toFixed(2)}</td><td className={`${number} font-semibold`}>{s.cumulative_gpa.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {data.history.semesters.map((s) => (
                <section key={s.semester}>
                  <h2 className="mt-8 mb-2 break-after-avoid text-lg font-bold">{s.semester}</h2>
                  <table className="w-full table-fixed text-sm">
                    <thead>
                      <tr className={headRow}>
                        <th scope="col" className={cell}>Course</th><th scope="col" className={`${number} w-16`}>Credits</th>
                        <th scope="col" className={`${number} w-20`}>Score</th><th scope="col" className={`${number} w-16`}>Grade</th>
                      </tr>
                    </thead>
                    <tbody>
                      {confirmed.filter((m) => m.semester === s.semester).map((m) => (
                        <tr key={m.id} className={row}>
                          <td className={`${cell} break-words`}>
                            <bdi>{m.course_name}</bdi>{retaken.has(m.id) && <span className="text-slate-600"> (retaken later)</span>}
                          </td>
                          <td className={number}>{m.credit_hours}</td><td className={number}>{m.score}%</td>
                          <td className={`${number} font-semibold`}>{m.letter_grade ?? '–'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              ))}

              <p className="mt-10 break-inside-avoid text-xs text-slate-600">
                {data.record.course_count < confirmed.length && 'The CGPA and credit hours at the top count a retaken course once. '}
                Made with AcademicSync from grades the student entered or uploaded. This is not an official transcript.
              </p>
            </>
          )}
      </main>
    </div>
  )
}
