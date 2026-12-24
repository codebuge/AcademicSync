import Image from 'next/image'
import Link from 'next/link'
import { ArrowRight } from 'lucide-react'
import { GpaPlayground } from '@/components/GpaPlayground'
import { Logo } from '@/components/Logo'
import { Navbar } from '@/components/Navbar'
import dashboard from '@/public/home/dashboard.png'
import goals from '@/public/home/goals.png'
import planner from '@/public/home/planner.png'

const TOOLS = [
  { title: 'Your own grading scale', text: 'Set the percentages and points your university uses. Every GPA follows them.' },
  { title: 'Course marks', text: 'Save each quiz and assignment, and see the score you need on the final for each grade.', href: '/try#final-exam' },
  { title: 'What-if simulator', text: 'Try different grades for planned courses. Your real marks never change.' },
  { title: 'Transcript upload', text: 'From semester 2, upload your transcript PDF to add official grades.' },
  { title: 'Next semester', text: 'Once every course has a grade, move on with one click.' },
]

const STEPS = [
  { title: 'Create your account', text: 'Tell us your semester and add a photo of your grading scale.' },
  { title: 'Add your marks', text: 'Type them in, or upload a screenshot of your results.' },
  { title: 'Watch the line', text: 'Your GPA, trend and goals update with every mark.' },
]

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[#131a26] text-slate-100 selection:bg-emerald-400 selection:text-slate-950">
      <Navbar />

      <main>
        <section>
          <GpaPlayground>
            <h1 className="text-balance text-5xl font-extrabold leading-[1.04] tracking-tight text-white sm:text-6xl xl:text-7xl">
              Every mark moves the line.
            </h1>
            <p className="mt-6 max-w-lg text-pretty text-lg text-slate-300 sm:text-xl">
              AcademicSync tracks your GPA each semester and shows what it takes to reach the one you want.
            </p>
            <div className="mt-8 flex flex-col gap-4 sm:flex-row">
              <Link href="/signup" className="neo-button-primary inline-flex items-center justify-center gap-2 px-7 py-3.5">
                Create free account <ArrowRight size={18} aria-hidden="true" />
              </Link>
              <Link href="/try" className="neo-button inline-flex items-center justify-center px-7 py-3.5 font-medium">
                Use the free calculator
              </Link>
            </div>
          </GpaPlayground>
        </section>

        <section id="features" className="scroll-mt-16 bg-[#182232] py-24 sm:py-32">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid gap-5 lg:grid-cols-2 lg:items-end lg:gap-16">
              <h2 className="text-balance text-4xl font-bold tracking-tight text-white sm:text-5xl">Open it and know where you stand</h2>
              <p className="max-w-lg text-pretty text-lg text-slate-300">
                Your CGPA, this semester, your credits and your goal are on one screen, with the courses that affect your GPA most.
              </p>
            </div>
            <Image
              src={dashboard} placeholder="blur" sizes="(min-width: 1152px) 1088px, 100vw"
              alt="AcademicSync dashboard with cumulative GPA, latest GPA, GPA trend and grade mix"
              className="mt-12 h-auto w-full rounded-2xl border border-slate-600/70!"
            />
            <p className="mt-3 text-sm text-slate-400">Real app screens, shown with sample data.</p>

            <div className="mt-24 grid gap-16 sm:mt-32 lg:grid-cols-2 lg:gap-12">
              <article>
                <h3 className="text-balance text-3xl font-bold tracking-tight text-white">A straight answer on your goal</h3>
                <p className="mt-3 max-w-md text-pretty text-slate-300">
                  Set a target GPA and see your best, expected and worst case. If the target is out of reach, it tells you.
                </p>
                <Image src={goals} placeholder="blur" sizes="(min-width: 1024px) 520px, 100vw"
                  alt="Goals page comparing best, expected and worst case GPA with a target"
                  className="mt-8 h-auto w-full rounded-2xl border border-slate-600/70!" />
              </article>
              <article className="lg:mt-28">
                <h3 className="text-balance text-3xl font-bold tracking-tight text-white">A course load you can handle</h3>
                <p className="mt-3 max-w-md text-pretty text-slate-300">
                  List the courses you plan to take and see if the semester looks light, balanced or heavy for you.
                </p>
                <Image src={planner} placeholder="blur" sizes="(min-width: 1024px) 520px, 100vw"
                  alt="Planner page with four planned courses and a balanced workload label"
                  className="mt-8 h-auto w-full rounded-2xl border border-slate-600/70!" />
              </article>
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-5 py-24 sm:px-8 sm:py-32">
          <h2 className="text-balance text-4xl font-bold tracking-tight text-white sm:text-5xl">Also in your account</h2>
          <dl className="mt-10">
            {TOOLS.map(({ title, text, href }) => (
              <div key={title} className="grid gap-1.5 border-t border-slate-700! py-6 md:grid-cols-[1fr_1.4fr] md:gap-10">
                <dt className="text-xl font-semibold text-white">{title}</dt>
                <dd className="text-pretty text-slate-300">
                  {text}
                  {href && <> <Link href={href} className="whitespace-nowrap font-medium text-emerald-400 hover:underline">Try the final exam calculator</Link></>}
                </dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="how-it-works" className="mx-auto max-w-6xl scroll-mt-16 px-5 pb-24 sm:px-8 sm:pb-32">
          <h2 className="text-4xl font-bold tracking-tight text-white sm:text-5xl">How it works</h2>
          <ol className="mt-12 grid gap-10 md:grid-cols-3">
            {STEPS.map(({ title, text }, i) => (
              <li key={title}>
                <span className="text-5xl font-extrabold text-emerald-400" aria-hidden="true">{i + 1}</span>
                <h3 className="mt-3 text-xl font-semibold text-white">{title}</h3>
                <p className="mt-1.5 text-pretty text-slate-300">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="bg-emerald-400 text-slate-950">
          <div className="mx-auto flex max-w-6xl flex-col items-start gap-8 px-5 py-20 sm:px-8 sm:py-24 lg:flex-row lg:items-center lg:justify-between">
            <h2 className="max-w-2xl text-balance text-4xl font-extrabold tracking-tight sm:text-6xl">Start with this semester&apos;s marks.</h2>
            <Link href="/signup" className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-[#131a26] px-8 py-4 font-semibold text-white transition-colors hover:bg-[#0b101a] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-slate-950">
              Create free account <ArrowRight size={18} aria-hidden="true" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="px-5 py-10 text-sm text-slate-400 sm:px-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-5 sm:flex-row">
          <p className="flex items-center gap-2">
            <Logo size={20} /> &copy; {new Date().getFullYear()} AcademicSync
          </p>
          <nav aria-label="Footer" className="flex gap-6">
            <Link href="/try" className="hover:text-emerald-400">Calculator</Link>
            <Link href="/login" className="hover:text-emerald-400">Log in</Link>
            <Link href="/signup" className="hover:text-emerald-400">Sign up</Link>
          </nav>
        </div>
      </footer>
    </div>
  )
}
