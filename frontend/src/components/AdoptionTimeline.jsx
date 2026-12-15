'use client'
import { Check, Clock, CircleDot } from 'lucide-react'
import { dateLabel } from '@/lib/format'

const ICON = { done: Check, due: CircleDot, upcoming: Clock }
const BADGE = {
  done: 'tone-good-box text-brand',
  due: 'tone-warn-box text-saffron',
  upcoming: 'surface-box text-muted',
}

export default function AdoptionTimeline({ data, compact = false }) {
  if (!data?.steps?.length) return null
  return (
    <div>
      <div className="mb-4 flex items-center gap-3 text-sm">
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-track">
          <div
            className="h-full rounded-full bg-brand transition-all duration-500"
            style={{ width: `${(data.done / data.total) * 100}%` }}
          />
        </div>
        <b className="num text-ink">{data.done}/{data.total}</b>
      </div>
      <ol className={compact ? 'grid gap-3 sm:grid-cols-2 lg:grid-cols-3' : 'space-y-3'}>
        {data.steps.map((s) => {
          const Icon = ICON[s.status] || Clock
          const done = s.status === 'done'
          return (
            <li
              key={s.key}
              className={`flex items-center gap-3.5 rounded-xl border p-3.5 transition-colors ${
                done
                  ? 'border-[var(--brand-border)] bg-[var(--brand-soft)]/45'
                  : 'surface-box'
              }`}
            >
              <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full ${BADGE[s.status] || BADGE.upcoming}`}>
                <Icon size={done ? 17 : 15} strokeWidth={done ? 2.6 : 2} />
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold leading-snug text-ink">{s.title}</div>
                <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-muted">
                  <span>{s.when}{!done ? `, by ${dateLabel(s.due)}` : ''}</span>
                  {done && <span className="font-semibold text-brand">· Done</span>}
                </div>
                {!compact && (
                  <p className="mt-1 text-sm text-muted">
                    {done ? 'Done. DISHA found this in your profile or statements.' : s.hint}
                  </p>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
