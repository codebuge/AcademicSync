'use client'

import { useState, useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { ImageIcon, Info, X } from 'lucide-react'
import { AuthField, AuthHeader, AuthMessage, AuthSubmit, authControlClass } from '@/components/AuthForm'

const signupSchema = z.object({
  email: z.string().email('Please enter a valid email'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
  full_name: z.string().min(2, 'Full name is required'),
  current_semester: z.number().min(1).max(12),
})

type SignupForm = z.infer<typeof signupSchema>
type OCRError = 'GRADING_SCALE_LOW_CONFIDENCE' | 'GRADING_SCALE_MALFORMED' | null

export default function SignupPage() {
  const router = useRouter()
  const [isLoading, setIsLoading] = useState(false)
  const [ocrError, setOcrError] = useState<OCRError>(null)
  const [authError, setAuthError] = useState<string | null>(null)
  const [fileMissing, setFileMissing] = useState(false)
  const [gradingFile, setGradingFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [hasDraft, setHasDraft] = useState(false)

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const draft = sessionStorage.getItem('try_gpa_draft')
      if (draft) {
        setHasDraft(true)
      }
    }
  }, [])

  const handleDismissDraft = () => {
    sessionStorage.removeItem('try_gpa_draft')
    setHasDraft(false)
  }

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<SignupForm>({ 
    resolver: zodResolver(signupSchema), 
    defaultValues: { current_semester: 1 } 
  })

  const handleFileChange = (file: File) => {
    setGradingFile(file)
    setFileMissing(false)
    setOcrError(null)
    const reader = new FileReader()
    reader.onloadend = () => setPreview(reader.result as string)
    reader.readAsDataURL(file)
  }

  const onSubmit = async (data: SignupForm) => {
    if (!gradingFile) {
      setFileMissing(true)
      return
    }
    setIsLoading(true)
    setAuthError(null)
    setOcrError(null)

    try {
      const formData = new FormData()
      formData.append('email', data.email)
      formData.append('password', data.password)
      formData.append('full_name', data.full_name)
      formData.append('current_semester', String(data.current_semester))
      formData.append('grading_scale_image', gradingFile)
      const res = await fetch('/api/auth/signup', { method: 'POST', body: formData })
      const body = await res.json()

      if (!res.ok) {
        const code = body.code || body.detail?.code
        if (code === 'GRADING_SCALE_LOW_CONFIDENCE' || code === 'GRADING_SCALE_MALFORMED') {
          setOcrError(code)
        } else {
          setAuthError(typeof body.detail === 'string' ? body.detail : 'Signup failed. Please check your details and try again.')
        }
        return
      }
      router.push('/login?registered=1')
    } catch {
      setAuthError('Network error. Please check your connection.')
    } finally {
      setIsLoading(false)
    }
  }

  const scaleError = fileMissing ? 'Add a photo or screenshot of your grading scale.'
    : ocrError === 'GRADING_SCALE_LOW_CONFIDENCE' ? 'That image is too blurry to read. Use good light and hold the camera straight, then choose another.'
    : ocrError === 'GRADING_SCALE_MALFORMED' ? 'We could not find a grading table in that image. Choose one that shows percentages, letter grades and points.'
    : null

  return (
    <>
      <AuthHeader title="Create your account" text="Free, and set up in about a minute." />

      {hasDraft && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-amber-400/40! bg-amber-400/10 p-3.5 text-sm text-amber-100">
          <Info size={18} className="mt-px shrink-0" aria-hidden="true" />
          <p className="flex-1">We saved your GPA calculation. Sign up to keep it.</p>
          <button type="button" onClick={handleDismissDraft} aria-label="Discard saved calculation"
            className="-m-1.5 p-1.5 text-amber-200 hover:text-white">
            <X size={16} />
          </button>
        </div>
      )}
      {authError && <AuthMessage type="error">{authError}</AuthMessage>}

      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-[1fr_9.5rem]">
          <AuthField {...register('full_name')} id="full_name" label="Full name" autoComplete="name" error={errors.full_name?.message} />
          <div>
            <label htmlFor="current_semester" className="mb-1.5 block text-sm font-medium text-slate-200">Current semester</label>
            <select {...register('current_semester', { valueAsNumber: true })} id="current_semester" className={authControlClass}>
              {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
            </select>
          </div>
        </div>
        <AuthField {...register('email')} id="email" type="email" label="Email" autoComplete="email"
          placeholder="you@university.edu" error={errors.email?.message} />
        <AuthField {...register('password')} id="password" type="password" label="Password" autoComplete="new-password"
          placeholder="At least 8 characters" error={errors.password?.message} />

        <div>
          <div className="mb-1.5 flex items-baseline justify-between text-sm">
            <span id="scale-label" className="font-medium text-slate-200">Your university&apos;s grading scale</span>
            <a href="/grading_scale_example.png" target="_blank" rel="noopener" className="text-emerald-400 hover:underline">See an example</a>
          </div>
          <label
            onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => { e.preventDefault(); setIsDragging(false); const f = e.dataTransfer.files[0]; if (f) handleFileChange(f) }}
            className={`flex min-h-24 cursor-pointer items-center gap-4 rounded-xl border border-dashed p-3 transition-colors focus-within:border-emerald-400! focus-within:ring-2 focus-within:ring-emerald-400/30 ${
              isDragging ? 'border-emerald-400! bg-emerald-400/10' : scaleError ? 'border-rose-400! bg-[#0f1622]' : 'border-slate-500! bg-[#0f1622] hover:border-slate-400!'
            }`}
          >
            <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only"
              aria-labelledby="scale-label" aria-invalid={!!scaleError} aria-describedby={scaleError ? 'scale-error' : 'scale-help'}
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) handleFileChange(f)
                e.target.value = '' // so choosing the same file again still counts
              }} />
            {preview ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={preview} alt="" className="h-[4.5rem] w-24 shrink-0 rounded-lg object-cover" />
            ) : (
              <span className="flex h-[4.5rem] w-16 shrink-0 items-center justify-center text-emerald-400"><ImageIcon size={28} aria-hidden="true" /></span>
            )}
            <span className="min-w-0 text-sm">
              <span className="block truncate font-medium text-white">{gradingFile ? gradingFile.name : 'Add a photo or screenshot'}</span>
              <span id="scale-help" className="mt-0.5 block text-slate-400">
                {gradingFile ? 'Click to choose a different image.' : 'We read your grade limits from it. PNG, JPG or WebP, up to 5 MB.'}
              </span>
            </span>
          </label>
          {scaleError && <p id="scale-error" role="alert" className="mt-1.5 text-sm text-rose-300">{scaleError}</p>}
        </div>

        <AuthSubmit loading={isLoading} loadingText="Creating your account…">Create account</AuthSubmit>
      </form>

      <p className="mt-8 text-slate-300">
        Already have an account?{' '}
        <Link href="/login" className="font-semibold text-emerald-400 hover:underline">Log in</Link>
      </p>
    </>
  )
}
