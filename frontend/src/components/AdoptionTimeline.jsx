'use client'
import { Check, Clock, CircleDot } from 'lucide-react'
import { dateLabel } from '@/lib/format'

const ICON = { done: Check, due: CircleDot, upcoming: Clock }
const TONE = { done: 'bg-brand text-white', due: 'bg-saffron text-white', upcoming: 'bg-[#eee7d6] text-muted' }

export default function AdoptionTimeline({ data, compact = false }) {
  if (!data?.steps?.length) return null
  return (
    <div>
      <div className="mb-3 flex items-center gap-3 text-sm">
        <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-[#eee7d6]"><div className="h-full bg-brand" style={{ width: `${(data.done / data.total) * 100}%` }} /></div>
        <b className="num">{data.done}/{data.total}</b>
      </div>
      <ol className={compact ? 'grid gap-2 sm:grid-cols-2 lg:grid-cols-3' : 'space-y-3'}>
        {data.steps.map((s) => {
          const Icon = ICON[s.status]
          return (
            <li key={s.key} className="flex gap-3 rounded-xl border border-line bg-white p-3">
              <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${TONE[s.status]}`}><Icon size={16} /></span>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2"><b>{s.title}</b><span className="text-xs text-muted">{s.when}{s.status !== 'done' ? `, by ${dateLabel(s.due)}` : ''}</span></div>
                {!compact && <p className="mt-0.5 text-sm text-muted">{s.status === 'done' ? 'Done. DISHA found this in your profile or statements.' : s.hint}</p>}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
