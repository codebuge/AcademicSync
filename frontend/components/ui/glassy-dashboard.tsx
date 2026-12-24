'use client'

import { useId, useRef, useState, type ReactNode } from 'react'
import { useGSAP } from '@gsap/react'
import { gsap } from 'gsap'
import './glassy-dashboard.css'

gsap.registerPlugin(useGSAP)

type Tone = 'teal' | 'coral' | 'ochre' | 'violet' | 'ink'

/** Frosted stage that plays the entrance motion once its content is mounted. */
export function GlassyDashboard({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null)

  useGSAP(() => {
    gsap.matchMedia().add('(prefers-reduced-motion: no-preference)', () => {
      const all = gsap.utils.selector(root)
      const reveal = (targets: Element[], vars: gsap.TweenVars, at: number) => {
        if (targets.length) timeline.from(targets, vars, at)
      }
      const timeline = gsap.timeline({ defaults: { ease: 'power3.out' } })
      reveal(all('[data-gd-enter]'), { y: 18, opacity: 0, stagger: 0.045, duration: 0.5, clearProps: 'transform,opacity' }, 0)
      reveal(all('.gd-line-reveal'), { clipPath: 'inset(0 100% 0 0)', duration: 0.8, clearProps: 'clipPath' }, 0.15)
      reveal(all('.gd-ring-draw'), { attr: { 'stroke-dasharray': '0 100' }, duration: 0.8 }, 0.15)
      reveal(all('.gd-fill'), { scaleX: 0, stagger: 0.045, duration: 0.6, clearProps: 'transform' }, 0.2)
      all('[data-gd-count]').forEach((el) => {
        const { gdCount, gdDecimals } = (el as HTMLElement).dataset
        const counter = { value: 0 }
        timeline.to(counter, {
          value: Number(gdCount), duration: 0.75,
          onUpdate: () => { el.textContent = counter.value.toFixed(Number(gdDecimals)) },
        }, 0.1)
      })
    })
  }, { scope: root })

  return <div className="gd-app" ref={root}>{children}</div>
}

export function Counter({ value, decimals = 0 }: { value: number; decimals?: number }) {
  const text = value.toFixed(decimals)
  return (
    <>
      <span data-gd-count={value} data-gd-decimals={decimals} aria-hidden="true">{text}</span>
      <span className="sr-only">{text}</span>
    </>
  )
}

export function Panel({ title, action, span, children }: {
  title: string; action?: ReactNode; span: 4 | 5 | 7 | 8 | 12; children: ReactNode
}) {
  return (
    <section className="gd-panel" data-span={span} data-gd-enter>
      <header className="gd-panel-head"><h2>{title}</h2>{action}</header>
      {children}
    </section>
  )
}

export function Metric({ title, icon, note, featured, children }: {
  title: string; icon: ReactNode; note: string; featured?: boolean; children: ReactNode
}) {
  return (
    <article className="gd-metric" data-featured={featured || undefined} data-gd-enter>
      <div className="gd-metric-head">{title}<span aria-hidden="true">{icon}</span></div>
      <strong>{children}</strong>
      <small>{note}</small>
    </article>
  )
}

export function Meter({ label, percent, tone = 'teal' }: { label: string; percent: number; tone?: Tone }) {
  return (
    <div className="gd-track" role="meter" aria-label={label} aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100}>
      <span className="gd-fill" data-tone={tone} style={{ width: `${percent}%` }} />
    </div>
  )
}

export interface GpaPoint { semester: string; gpa: number; cumulative_gpa: number }

const HEIGHT = 200
const WIDTH = 600

function curve(points: [number, number][]) {
  return points.reduce((path, [x, y], i) => {
    if (i === 0) return `M ${x} ${y}`
    const [px, py] = points[i - 1]
    const mid = (x + px) / 2
    return `${path} C ${mid} ${py}, ${mid} ${y}, ${x} ${y}`
  }, '')
}

export function GpaLineChart({ points, target }: { points: GpaPoint[]; target: number | null }) {
  const fillId = useId()
  const [active, setActive] = useState<number | null>(null)
  const max = Math.max(target ?? 0, ...points.map((p) => Math.max(p.gpa, p.cumulative_gpa))) > 4 ? 5 : 4
  const ticks = Array.from({ length: max + 1 }, (_, i) => max - i)
  const left = (i: number) => (points.length === 1 ? 50 : (i / (points.length - 1)) * 100)
  const top = (value: number) => (1 - value / max) * 100
  const line = (key: 'gpa' | 'cumulative_gpa') =>
    curve(points.map((p, i) => [(left(i) / 100) * WIDTH, (top(p[key]) / 100) * HEIGHT]))
  // Every label fits up to about six semesters; past that, show every second one.
  const step = points.length > 6 ? 2 : 1
  const shown = active === null ? null : points[active]

  return (
    <div className="gd-line">
      <div className="gd-line-y" aria-hidden="true">{ticks.map((t) => <span key={t}>{t}</span>)}</div>
      <div className="gd-line-plot" onMouseLeave={() => setActive(null)}>
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id={fillId} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="var(--gd-teal)" stopOpacity=".32" />
              <stop offset="1" stopColor="var(--gd-teal)" stopOpacity="0" />
            </linearGradient>
          </defs>
          {ticks.map((t) => (
            <line key={t} className="gd-line-grid" x1="0" x2={WIDTH} y1={(top(t) / 100) * HEIGHT} y2={(top(t) / 100) * HEIGHT} />
          ))}
          {target !== null && (
            <line className="gd-line-target" x1="0" x2={WIDTH} y1={(top(target) / 100) * HEIGHT} y2={(top(target) / 100) * HEIGHT} />
          )}
          {points.length > 1 && (
            <g className="gd-line-reveal">
              <path d={`${line('cumulative_gpa')} V ${HEIGHT} H 0 Z`} fill={`url(#${fillId})`} />
              <path className="gd-line-path" data-tone="coral" d={line('gpa')} />
              <path className="gd-line-path" data-tone="teal" d={line('cumulative_gpa')} />
            </g>
          )}
        </svg>
        {points.map((p, i) => (
          <button
            key={p.semester} type="button" className="gd-zone"
            style={{ left: `${left(i)}%`, width: `${Math.min(30, 100 / points.length)}%` }}
            aria-label={`${p.semester}: semester GPA ${p.gpa.toFixed(2)}, CGPA ${p.cumulative_gpa.toFixed(2)}`}
            onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} onClick={() => setActive(i)}
          />
        ))}
        {points.map((p, i) => (
          <span key={p.semester} aria-hidden="true">
            <i className="gd-dot" data-tone="coral" style={{ left: `${left(i)}%`, top: `${top(p.gpa)}%` }} />
            <i className="gd-dot" data-tone="teal" style={{ left: `${left(i)}%`, top: `${top(p.cumulative_gpa)}%` }} />
          </span>
        ))}
        {shown && active !== null && (
          <div className="gd-tip" aria-hidden="true" style={{ left: `clamp(56px, ${left(active)}%, calc(100% - 56px))` }}>
            <strong>{shown.semester}</strong>
            <span>Semester GPA <b>{shown.gpa.toFixed(2)}</b></span>
            <span>CGPA <b>{shown.cumulative_gpa.toFixed(2)}</b></span>
          </div>
        )}
      </div>
      <div className="gd-line-x" aria-hidden="true">
        {points.map((p, i) => i % step === 0 && <span key={p.semester} style={{ left: `${left(i)}%` }}>{p.semester}</span>)}
      </div>
    </div>
  )
}

export function Legend({ entries }: { entries: { label: string; tone: Tone }[] }) {
  return (
    <div className="gd-legend">
      {entries.map(({ label, tone }) => <span key={label}><i data-tone={tone} aria-hidden="true" />{label}</span>)}
    </div>
  )
}

export function RingChart({ segments, unit }: { segments: { label: string; count: number; tone: Tone }[]; unit: string }) {
  const maskId = useId()
  const total = segments.reduce((sum, s) => sum + s.count, 0)
  const share = (count: number) => (count / total) * 100
  const ring = { cx: 62, cy: 62, r: 47, fill: 'none', pathLength: 100 }

  return (
    <div className="gd-ring">
      <div className="gd-ring-plot">
        <svg viewBox="0 0 124 124" aria-hidden="true">
          <mask id={maskId}>
            <circle {...ring} className="gd-ring-draw" stroke="white" strokeWidth="15" strokeDasharray="100 0" />
          </mask>
          <g transform="rotate(-90 62 62)">
            <g mask={`url(#${maskId})`}>
              {segments.map((s, i) => (
                <circle
                  key={s.label} {...ring} data-tone={s.tone} stroke="var(--gd-series)" strokeWidth="14"
                  strokeDasharray={`${share(s.count) - (segments.length > 1 ? 1.2 : 0)} 100`}
                  strokeDashoffset={-segments.slice(0, i).reduce((sum, prev) => sum + share(prev.count), 0)}
                />
              ))}
            </g>
          </g>
        </svg>
        <div className="gd-ring-total"><strong><Counter value={total} /></strong><span className="gd-note">{unit}</span></div>
      </div>
      <ul className="gd-ring-list">
        {segments.map((s) => (
          <li key={s.label}>
            <span><i data-tone={s.tone} aria-hidden="true" />{s.label}</span>
            <span className="gd-track" aria-hidden="true"><span className="gd-fill" data-tone={s.tone} style={{ width: `${share(s.count)}%` }} /></span>
            <b>{s.count}</b>
          </li>
        ))}
      </ul>
    </div>
  )
}
