'use client'

import { useState, useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import Link from 'next/link'
import { createClient } from '@/lib/supabase'
import { ArrowLeft } from 'lucide-react'
import { AuthField, AuthHeader, AuthMessage, AuthSubmit } from '@/components/AuthForm'

const forgotPasswordSchema = z.object({
  email: z.string().email('Please enter a valid email address'),
})

type ForgotPasswordForm = z.infer<typeof forgotPasswordSchema>

export default function ForgotPasswordPage() {
  const [authError, setAuthError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [isLoading, setIsLoading] = useState(false)

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ForgotPasswordForm>({ resolver: zodResolver(forgotPasswordSchema) })

  // Check URL query string or hash fragment for errors from Supabase (e.g. otp_expired)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const urlParams = new URLSearchParams(window.location.search)
    const hashParams = new URLSearchParams(window.location.hash.substring(1))

    const errorCode = urlParams.get('error_code') || hashParams.get('error_code')
    const errorDesc = urlParams.get('error_description') || hashParams.get('error_description')

    if (errorCode === 'otp_expired' || errorDesc?.includes('expired')) {
      setAuthError('Your password reset link has expired or was already used. Please enter your email below to receive a new link.')
    } else if (errorDesc) {
      setAuthError(decodeURIComponent(errorDesc.replace(/\+/g, ' ')))
    }
  }, [])

  const onSubmit = async (data: ForgotPasswordForm) => {
    setIsLoading(true)
    setAuthError(null)
    try {
      const supabase = createClient()
      const redirectTo = `${window.location.origin}/auth/callback?next=/reset-password`
      const { error } = await supabase.auth.resetPasswordForEmail(data.email, {
        redirectTo,
      })

      if (error) {
        setAuthError(error.message)
        return
      }

      setSuccess(true)
    } catch {
      setAuthError('An unexpected error occurred. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <>
      <AuthHeader title="Reset your password" text="Enter your email and we will send you a reset link." />

      {success ? (
        <AuthMessage type="success">
          If an account exists for that email, a reset link is on its way. Check your inbox and spam folder.
        </AuthMessage>
      ) : (
        <>
          {authError && <AuthMessage type="error">{authError}</AuthMessage>}
          <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-5">
            <AuthField {...register('email')} id="email" type="email" label="Email" autoComplete="email"
              placeholder="you@university.edu" error={errors.email?.message} />
            <AuthSubmit loading={isLoading} loadingText="Sending link…">Send reset link</AuthSubmit>
          </form>
        </>
      )}

      <Link href="/login" className="mt-8 inline-flex items-center gap-2 font-semibold text-emerald-400 hover:underline">
        <ArrowLeft size={16} aria-hidden="true" /> Back to log in
      </Link>
    </>
  )
}
