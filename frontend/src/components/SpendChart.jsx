'use client'
import { label, rupee } from '@/lib/format'

export function CategoryBars({ rows }) {
  if (!rows?.length) return <p className="text-sm text-muted">No spending in this month.</p>
  const max = Math.max(...rows.map((r) => r.amount))
  const total = rows.reduce((a, r) => a + r.amount, 0)
  return (
    <div className="space-y-2.5">
      {rows.slice(0, 10).map((r, i) => (
        <div key={r.category} className="flex items-center gap-3 text-sm">
          <span className="w-36 shrink-0 truncate font-medium text-muted">{label(r.category)}</span>
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-track">
            <div
              className={`h-full rounded-full transition-all duration-500 ${i % 2 === 0 ? 'bg-brand' : 'bg-steel'}`}
              style={{
                width: `${(r.amount / max) * 100}%`,
                opacity: Math.max(0.55, 1 - Math.floor(i / 2) * 0.1),
              }}
            />
          </div>
          <span className="num w-24 text-right font-semibold">{rupee(r.amount)}</span>
          <span className="num w-10 text-right text-xs text-muted">{Math.round((r.amount / total) * 100)}%</span>
        </div>
      ))}
    </div>
  )
}

export function IncomeSpend({ rows }) {
  if (!rows?.length) return null
  const max = Math.max(...rows.flatMap((r) => [r.income, r.spend]), 1)
  return (
    <div className="surface-box rounded-xl p-4">
      <div className="flex h-44 items-end gap-3 sm:gap-4">
        {rows.map((r) => (
          <div key={r.month} className="flex flex-1 flex-col items-center gap-1.5">
            <div className="flex h-36 w-full items-end justify-center gap-1.5">
              <div
                title={`Income ${rupee(r.income)}`}
                className="w-1/3 max-w-[18px] rounded-t-md bg-brand transition-all duration-500"
                style={{ height: `${Math.max(4, (r.income / max) * 100)}%` }}
              />
              <div
                title={`Spent ${rupee(r.spend)}`}
                className="w-1/3 max-w-[18px] rounded-t-md bg-saffron transition-all duration-500"
                style={{ height: `${Math.max(4, (r.spend / max) * 100)}%` }}
              />
            </div>
            <span className="num text-xs font-medium text-muted">{r.month.slice(5)}/{r.month.slice(2, 4)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
