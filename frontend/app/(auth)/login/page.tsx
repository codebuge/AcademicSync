'use client'

import { useState, useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { createClient } from '@/lib/supabase'
import { AuthField, AuthHeader, AuthMessage, AuthSubmit } from '@/components/AuthForm'

const loginSchema = z.object({
  email: z.string().email('Please enter a valid email'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
})

type LoginForm = z.infer<typeof loginSchema>

export default function LoginPage() {
  const router = useRouter()
  const [registered, setRegistered] = useState(false)
  const [authError, setAuthError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      if (params.get('registered') === '1') {
        setRegistered(true)
      }
    }
  }, [])

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginForm>({ resolver: zodResolver(loginSchema) })

  const onSubmit = async (data: LoginForm) => {
    setIsLoading(true)
    setAuthError(null)
    try {
      const supabase = createClient()
      const { error } = await supabase.auth.signInWithPassword({
        email: data.email,
        password: data.password,
      })
      if (error) {
        setAuthError(error.message)
        return
      }
      router.push('/dashboard')
      router.refresh()
    } catch {
      setAuthError('An unexpected error occurred. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <>
      <AuthHeader title="Welcome back" text="Log in to see your grades and goals." />

      {registered && !authError && <AuthMessage type="success">Your account is ready. Log in to get started.</AuthMessage>}
      {authError && <AuthMessage type="error">{authError}</AuthMessage>}

      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-5">
        <AuthField {...register('email')} id="email" type="email" label="Email" autoComplete="email"
          placeholder="you@university.edu" error={errors.email?.message} />
        <AuthField {...register('password')} id="password" type="password" label="Password" autoComplete="current-password"
          error={errors.password?.message}
          action={<Link href="/forgot-password" className="text-emerald-400 hover:underline">Forgot password?</Link>} />
        <AuthSubmit loading={isLoading} loadingText="Logging in…">Log in</AuthSubmit>
      </form>

      <p className="mt-8 text-slate-300">
        New to AcademicSync?{' '}
        <Link href="/signup" className="font-semibold text-emerald-400 hover:underline">Create a free account</Link>
      </p>
    </>
  )
}
