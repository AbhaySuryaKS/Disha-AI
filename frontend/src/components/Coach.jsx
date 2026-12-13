'use client'
import Link from 'next/link'
import { Sparkles, TriangleAlert } from 'lucide-react'
import { useApi } from '@/lib/useApi'
import { Card, Chip, Loading } from './ui'

const TONE = { on_track: ['good', 'On track'], watch: ['warn', 'Needs attention'], at_risk: ['bad', 'At risk'] }

export default function Coach({ userId }) {
  const { data, loading, error } = useApi(`/wellness/coach/${userId}`)
  if (loading) return <Card className="coach"><Loading text="Your CA is reading your numbers" /></Card>
  if (error) return null
  if (!data?.available) {
    return (
      <Card className="coach" title="AI coach is off" sub="Add GEMINI_API_KEY to backend/.env to get a written review of your finances here." />
    )
  }
  const [tone, text] = TONE[data.status] || ['neutral', 'Review']
  return (
    <Card className="coach">
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand text-white"><Sparkles size={18} /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><span className="label">Your CA's read</span><Chip tone={tone}>{text}</Chip></div>
          <p className="mt-1 font-serif text-xl font-semibold leading-snug">{data.headline}</p>
        </div>
      </div>
      {data.priorities?.length > 0 && (
        <ol className="mt-4 grid gap-3 md:grid-cols-2">
          {data.priorities.map((p, i) => (
            <li key={i} className="rounded-xl border border-line bg-white/70 p-3">
              <div className="flex gap-2"><span className="num grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-soft text-sm font-bold text-brand">{i + 1}</span><b>{p.title}</b></div>
              <p className="mt-1 text-sm text-muted">{p.why}</p>
              <p className="mt-1 text-sm font-semibold">{p.action}</p>
            </li>
          ))}
        </ol>
      )}
      {data.watch_outs?.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {data.watch_outs.map((w, i) => <li key={i} className="flex gap-2 text-danger"><TriangleAlert size={15} className="mt-0.5 shrink-0" />{w}</li>)}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">Written by AI from your own statements. <Link className="underline" href="/ask">Ask a follow-up</Link></p>
    </Card>
  )
}
