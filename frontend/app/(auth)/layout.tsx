import Link from 'next/link'
import { Logo } from '@/components/Logo'

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-[#131a26] text-slate-100 lg:grid lg:grid-cols-[1.1fr_1fr]">
      <aside className="relative hidden h-dvh overflow-hidden p-12 lg:sticky lg:top-0 lg:block xl:p-16">
        <p className="relative z-10 mt-[8vh] max-w-md text-balance text-5xl font-extrabold leading-[1.08] tracking-tight text-white xl:text-6xl">
          See where your GPA is heading.
        </p>
        <p className="relative z-10 mt-5 max-w-sm text-pretty text-lg text-slate-300">
          Every mark you add moves the line. AcademicSync does the math.
        </p>

        {/* The curve from the logo, drawn over a semester grid. */}
        <svg viewBox="0 0 800 480" preserveAspectRatio="xMidYMax slice" fill="none" aria-hidden="true"
          className="absolute inset-x-0 bottom-0 h-[56%] w-full">
          <defs>
            <linearGradient id="auth-curve" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="800" y2="0">
              <stop stopColor="#34d399" stopOpacity="0" />
              <stop offset=".45" stopColor="#34d399" />
            </linearGradient>
          </defs>
          <path stroke="#334155" strokeWidth="1.5" strokeDasharray="2 10" strokeLinecap="round"
            d="M100 80V480M200 80V480M300 80V480M400 80V480M500 80V480M600 80V480M700 80V480" />
          <path className="auth-curve" pathLength="1" stroke="url(#auth-curve)" strokeWidth="44" strokeLinecap="round"
            d="M-40 400C390 400 330 110 700 96" />
        </svg>
      </aside>

      <main className="flex min-h-dvh flex-col bg-[#182232] px-5 py-8 sm:px-10 lg:border-l lg:border-slate-700/50!">
        <Link href="/" className="mx-auto flex w-full max-w-md items-center gap-2.5 rounded-lg">
          <Logo size={34} />
          <span className="text-xl font-bold tracking-tight text-white">Academic<span className="text-emerald-400">Sync</span></span>
        </Link>
        <div className="mx-auto my-auto w-full max-w-md py-10">{children}</div>
      </main>
    </div>
  )
}
