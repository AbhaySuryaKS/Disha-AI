'use client'
import Link from 'next/link'
import { ArrowRight, Sparkles, TriangleAlert } from 'lucide-react'
import { useApi } from '@/lib/useApi'
import { Card, Chip, ThinkingDots } from './ui'

const TONE = { on_track: ['good', 'On track'], watch: ['warn', 'Needs attention'], at_risk: ['bad', 'At risk'] }

export default function Coach({ userId }) {
  const { data, loading, error } = useApi(`/wellness/coach/${userId}`)
  if (loading) {
    return (
      <Card className="coach space-y-4">
        <ThinkingDots text="Your CA is reading your numbers" />
        <div className="space-y-2">
          <div className="skeleton h-6 w-3/4" />
          <div className="skeleton h-4 w-1/2" />
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="skeleton h-24 rounded-xl" />
          <div className="skeleton h-24 rounded-xl" />
        </div>
      </Card>
    )
  }
  if (error) return null
  if (!data?.available) {
    return (
      <Card
        className="coach"
        title="AI coach is off"
        sub="Add GEMINI_API_KEY to backend/.env to get a written review of your finances here."
      />
    )
  }
  const [tone, text] = TONE[data.status] || ['neutral', 'Review']
  return (
    <Card className="coach animate-fade-up">
      <div className="flex items-start gap-3.5">
        <span className="tone-steel-box grid h-10 w-10 shrink-0 place-items-center rounded-xl text-steel">
          <Sparkles size={18} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="label">Your CA&apos;s read</span>
            <Chip tone={tone}>{text}</Chip>
          </div>
          <p className="mt-1.5 font-serif text-xl font-semibold leading-snug text-ink sm:text-[1.32rem]">
            {data.headline}
          </p>
        </div>
      </div>
      {data.priorities?.length > 0 && (
        <ol className="mt-5 grid gap-4 md:grid-cols-2">
          {data.priorities.map((p, i) => (
            <li key={i} className="surface-box rounded-xl p-4">
              <div className="flex items-center gap-2.5">
                <span className="num tone-good-box grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-bold text-brand">
                  {i + 1}
                </span>
                <b className="text-[15px]">{p.title}</b>
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">{p.why}</p>
              <p className="mt-2 border-t border-line pt-2 text-sm font-semibold text-brand-deep">{p.action}</p>
            </li>
          ))}
        </ol>
      )}
      {data.watch_outs?.length > 0 && (
        <ul className="tone-bad-box mt-4 space-y-1.5 rounded-xl p-3.5 text-sm">
          {data.watch_outs.map((w, i) => (
            <li key={i} className="flex items-start gap-2">
              <TriangleAlert size={15} className="mt-0.5 shrink-0" />
              <span>{w}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-muted">
        <span>Written by AI from your own statements.</span>
        <Link className="inline-flex items-center gap-1 font-semibold text-brand hover:underline" href="/ask">
          Ask a follow-up <ArrowRight size={13} />
        </Link>
      </div>
    </Card>
  )
}
