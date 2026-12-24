'use client'

import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle, Award, Bell, BellOff, CalendarClock, CalendarPlus, CheckCircle2, PencilLine,
  ShieldAlert, Trophy,
} from 'lucide-react'
import api from '@/lib/api'
import { formatDate } from '@/lib/utils'
import type { AppNotification, NotificationType } from '@/types/academic-planning'

const POLL_INTERVAL_MS = 60_000

const META: Record<NotificationType, { icon: typeof Bell; color: string; label: string }> = {
  add_courses_reminder: { icon: CalendarPlus, color: '#3b82f6', label: 'Plan your courses' },
  enter_grades_reminder: { icon: PencilLine, color: '#8b5cf6', label: 'Enter your grades' },
  milestone_reached: { icon: Trophy, color: '#10b981', label: 'Milestone reached' },
  target_at_risk: { icon: AlertTriangle, color: '#f59e0b', label: 'Target at risk' },
  falling_behind_target: { icon: AlertTriangle, color: '#ef4444', label: 'Target unreachable' },
  academic_probation_warning: { icon: ShieldAlert, color: '#ef4444', label: 'Academic standing' },
  honors_eligible: { icon: Award, color: '#10b981', label: 'Honours eligible' },
  due_soon: { icon: CalendarClock, color: '#f59e0b', label: 'Coming up' },
}

export function NotificationFeed({ limit }: { limit?: number }) {
  const [notifications, setNotifications] = useState<AppNotification[]>([])
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    try {
      const { data } = await api.get<AppNotification[]>('/notifications')
      setNotifications(data)
    } catch {
      // A failed poll leaves the last-known feed on screen rather than
      // blanking it; the next tick retries.
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
    const id = setInterval(load, POLL_INTERVAL_MS)
    return () => clearInterval(id)
  }, [load])

  const markRead = async (id: string) => {
    // Optimistic: the row is already marked locally, and a failure just
    // means the next poll restores the unread state.
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)),
    )
    try {
      await api.patch(`/notifications/${id}/read`)
    } catch {
      load()
    }
  }

  const shown = limit ? notifications.slice(0, limit) : notifications

  if (loading) {
    return (
      <div className="glass-card rounded-2xl p-5">
        <div className="h-4 w-32 rounded bg-white/5 animate-pulse" />
      </div>
    )
  }

  return (
    <div className="glass-card rounded-2xl p-5">
      <div className="flex items-center gap-2 mb-4">
        <Bell size={16} className="text-emerald-400" />
        <h2 className="text-sm font-semibold text-white">Notifications</h2>
        {notifications.some((n) => !n.read_at) && (
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 tabular-nums">
            {notifications.filter((n) => !n.read_at).length} new
          </span>
        )}
      </div>

      {shown.length === 0 ? (
        <p className="flex items-center gap-2 text-xs text-slate-400">
          <BellOff size={14} />
          Nothing needs your attention right now.
        </p>
      ) : (
        <ul className="space-y-2">
          {shown.map((n) => {
            const meta = META[n.type] ?? {
              icon: Bell, color: '#64748b', label: n.type,
            }
            const Icon = meta.icon
            const unread = !n.read_at
            return (
              <li
                key={n.id}
                className={`flex items-start gap-3 rounded-xl p-3 border transition-colors ${
                  unread
                    ? 'bg-white/[0.04] border-white/10'
                    : 'bg-transparent border-transparent opacity-60'
                }`}
              >
                <div className="p-1.5 rounded-lg shrink-0" style={{ background: `${meta.color}18` }}>
                  <Icon size={14} style={{ color: meta.color }} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-medium text-white">{meta.label}</p>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {typeof n.payload?.message === 'string'
                      ? n.payload.message
                      : 'See your planner for details.'}
                  </p>
                  <p className="text-[11px] text-slate-500 mt-1">{formatDate(n.created_at)}</p>
                </div>
                {unread && (
                  <button
                    onClick={() => markRead(n.id)}
                    className="shrink-0 p-1 rounded-lg text-slate-500 hover:text-emerald-400 hover:bg-white/5 transition-colors"
                    title="Mark as read"
                    aria-label="Mark notification as read"
                  >
                    <CheckCircle2 size={14} />
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
