'use client'

import { useState } from 'react'
import { AlertCircle, ArrowRight, CheckCircle, Eye, EyeOff, Loader2 } from 'lucide-react'

// `!` on border colours: the global `* { border-color }` rule in globals.css wins otherwise.
export const authControlClass =
  'h-12 w-full rounded-xl border border-slate-600! bg-[#0f1622] px-4 text-base text-white placeholder:text-slate-500 transition-colors ' +
  'hover:border-slate-500! focus:border-emerald-400! focus:outline-none focus:ring-2 focus:ring-emerald-400/30 aria-invalid:border-rose-400!'

export function AuthHeader({ title, text }: { title: string; text: string }) {
  return (
    <header className="mb-8">
      <h1 className="text-balance text-3xl font-bold tracking-tight text-white sm:text-4xl">{title}</h1>
      <p className="mt-2 text-base text-slate-300">{text}</p>
    </header>
  )
}

export function AuthMessage({ type, children }: { type: 'error' | 'success'; children: React.ReactNode }) {
  const Icon = type === 'error' ? AlertCircle : CheckCircle
  return (
    <div role={type === 'error' ? 'alert' : 'status'}
      className={`mb-6 flex gap-3 rounded-xl border p-3.5 text-sm animate-slide-down ${
        type === 'error' ? 'border-rose-400/40! bg-rose-400/10 text-rose-200' : 'border-emerald-400/40! bg-emerald-400/10 text-emerald-200'
      }`}>
      <Icon size={18} className="mt-px shrink-0" aria-hidden="true" />
      <div>{children}</div>
    </div>
  )
}

interface AuthFieldProps extends React.ComponentProps<'input'> {
  id: string
  label: string
  error?: string
  action?: React.ReactNode
}

/** Labelled input with its error; password fields get a show/hide button. */
export function AuthField({ id, label, error, action, type, ...input }: AuthFieldProps) {
  const [shown, setShown] = useState(false)
  const isPassword = type === 'password'
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between text-sm">
        <label htmlFor={id} className="font-medium text-slate-200">{label}</label>
        {action}
      </div>
      <div className="relative">
        <input {...input} id={id} type={isPassword && shown ? 'text' : type}
          aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined}
          className={`${authControlClass} ${isPassword ? 'pr-12' : ''}`} />
        {isPassword && (
          <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? 'Hide password' : 'Show password'}
            className="absolute inset-y-0 right-0 flex w-12 items-center justify-center rounded-xl text-slate-400 transition-colors hover:text-white">
            {shown ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        )}
      </div>
      {error && <p id={`${id}-error`} className="mt-1.5 text-sm text-rose-300">{error}</p>}
    </div>
  )
}

export function AuthSubmit({ loading, loadingText, children }: { loading: boolean; loadingText: string; children: React.ReactNode }) {
  return (
    <button type="submit" disabled={loading}
      className="neo-button-primary flex h-12 w-full items-center justify-center gap-2 disabled:opacity-60">
      {loading ? <><Loader2 size={18} className="animate-spin" /> {loadingText}</> : <>{children} <ArrowRight size={18} aria-hidden="true" /></>}
    </button>
  )
}
