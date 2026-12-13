'use client'
import { label, rupee } from '@/lib/format'

export function CategoryBars({ rows }) {
  if (!rows?.length) return <p className="text-sm text-muted">No spending in this month.</p>
  const max = Math.max(...rows.map((r) => r.amount))
  const total = rows.reduce((a, r) => a + r.amount, 0)
  return (
    <div className="space-y-1.5">
      {rows.slice(0, 10).map((r) => (
        <div key={r.category} className="flex items-center gap-3 text-sm">
          <span className="w-36 shrink-0 truncate text-muted">{label(r.category)}</span>
          <div className="h-3 flex-1 overflow-hidden rounded-full bg-[#eee7d6]"><div className="h-full bg-brand" style={{ width: `${(r.amount / max) * 100}%` }} /></div>
          <span className="num w-24 text-right">{rupee(r.amount)}</span>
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
    <div className="flex h-44 items-end gap-4">
      {rows.map((r) => (
        <div key={r.month} className="flex flex-1 flex-col items-center gap-1">
          <div className="flex h-36 w-full items-end justify-center gap-1">
            <div title={`Income ${rupee(r.income)}`} className="w-1/3 rounded-t bg-brand" style={{ height: `${(r.income / max) * 100}%` }} />
            <div title={`Spent ${rupee(r.spend)}`} className="w-1/3 rounded-t bg-saffron" style={{ height: `${(r.spend / max) * 100}%` }} />
          </div>
          <span className="text-xs text-muted">{r.month.slice(5)}/{r.month.slice(2, 4)}</span>
        </div>
      ))}
    </div>
  )
}
