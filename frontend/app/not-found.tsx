import Link from 'next/link'
import { Logo } from '@/components/Logo'

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-[#131a26] px-5 text-center text-slate-100">
      <Logo size={56} />
      <h1 className="mt-6 text-3xl font-extrabold tracking-tight text-white">We can&apos;t find that page</h1>
      <p className="mt-3 max-w-sm text-slate-300">The link may be old or mistyped. Your grades are safe.</p>
      <Link href="/" className="neo-button-primary mt-8 inline-flex items-center px-7 py-3.5">Go to the home page</Link>
    </main>
  )
}
