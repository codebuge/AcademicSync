'use client'

import { useState } from 'react'
import { Mail } from 'lucide-react'
import api from '@/lib/api'
import { useAppStore } from '@/store/useAppStore'
import type { User } from '@/types'

export function EmailRemindersToggle() {
  const { user, setUser } = useAppStore()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async (on: boolean) => {
    setSaving(true)
    setError(null)
    try {
      const { data } = await api.patch<User>('/users/me', { email_reminders: on })
      setUser(data)
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      setError(typeof detail === 'string' ? detail : 'Could not save this. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="glass-panel rounded-2xl p-6">
      <label className="flex items-start gap-3 cursor-pointer">
        <Mail size={18} className="text-emerald-400 shrink-0 mt-0.5" />
        <span className="flex-1">
          <span className="block text-base font-semibold text-white">Email reminders</span>
          <span className="block text-xs text-slate-400 mt-1">
            Get an email before your exam and assignment dates, when a goal is at risk, or when this semester&apos;s grades are still missing.
          </span>
        </span>
        <input type="checkbox" checked={user?.email_reminders ?? false} disabled={!user || saving}
          onChange={(e) => save(e.target.checked)} className="w-5 h-5 mt-0.5 accent-emerald-500" />
      </label>
      {error && <p role="alert" className="text-sm text-red-400 mt-3">{error}</p>}
    </div>
  )
}
