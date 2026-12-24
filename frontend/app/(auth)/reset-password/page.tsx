'use client'

import { useState, useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useRouter } from 'next/navigation'
import { createClient } from '@/lib/supabase'
import { Loader2 } from 'lucide-react'
import { AuthField, AuthHeader, AuthMessage, AuthSubmit } from '@/components/AuthForm'

const resetPasswordSchema = z.object({
  password: z.string().min(8, 'Password must be at least 8 characters'),
  confirmPassword: z.string().min(8, 'Confirm password must be at least 8 characters'),
}).refine((data) => data.password === data.confirmPassword, {
  message: "Passwords don't match",
  path: ['confirmPassword'],
})

type ResetPasswordForm = z.infer<typeof resetPasswordSchema>

export default function ResetPasswordPage() {
  const router = useRouter()
  const [authError, setAuthError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [isVerifyingSession, setIsVerifyingSession] = useState(true)

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ResetPasswordForm>({ resolver: zodResolver(resetPasswordSchema) })

  useEffect(() => {
    const supabase = createClient()

    const handleRecoverySession = async () => {
      try {
        // Check for PKCE code in URL query params
        const searchParams = new URLSearchParams(window.location.search)
        const code = searchParams.get('code')

        if (code) {
          const { error } = await supabase.auth.exchangeCodeForSession(code)
          if (error) {
            setAuthError('Invalid or expired reset link. Please request a new password reset.')
          }
        } else {
          // Check existing session or URL hash fragment
          const { data: { session } } = await supabase.auth.getSession()
          if (!session && !window.location.hash.includes('access_token')) {
            setAuthError('No active recovery session found. Please click the reset link in your email again.')
          }
        }
      } catch {
        setAuthError('Failed to verify recovery link.')
      } finally {
        setIsVerifyingSession(false)
      }
    }

    handleRecoverySession()

    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'PASSWORD_RECOVERY' || session) {
        setAuthError(null)
      }
    })

    return () => {
      subscription.unsubscribe()
    }
  }, [])

  const onSubmit = async (data: ResetPasswordForm) => {
    setIsLoading(true)
    setAuthError(null)
    try {
      const supabase = createClient()
      const { error } = await supabase.auth.updateUser({
        password: data.password,
      })

      if (error) {
        setAuthError(error.message)
        return
      }

      setSuccess(true)
      setTimeout(() => {
        router.push('/login')
      }, 2500)
    } catch {
      setAuthError('An unexpected error occurred. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <>
      <AuthHeader title="Create a new password" text="Use at least 8 characters." />

      {isVerifyingSession ? (
        <p role="status" className="flex items-center gap-3 text-slate-300">
          <Loader2 size={20} className="animate-spin text-emerald-400" /> Checking your reset link…
        </p>
      ) : success ? (
        <AuthMessage type="success">Your password is updated. Taking you to log in…</AuthMessage>
      ) : (
        <>
          {authError && <AuthMessage type="error">{authError}</AuthMessage>}
          <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-5">
            <AuthField {...register('password')} id="password" type="password" label="New password" autoComplete="new-password"
              error={errors.password?.message} />
            <AuthField {...register('confirmPassword')} id="confirmPassword" type="password" label="Confirm new password" autoComplete="new-password"
              error={errors.confirmPassword?.message} />
            <AuthSubmit loading={isLoading} loadingText="Saving…">Save new password</AuthSubmit>
          </form>
        </>
      )}
    </>
  )
}
