'use client'
import { rupee } from '@/lib/format'

export default function SalarySplit({ m }) {
  const b = m?.budget
  if (!b || !m.income) return null
  const rows = [
    { k: 'Food, rent, bills', now: b.needs_actual, goal: b.needs_target, rule: '35%', over: b.needs_over > 0, bar: 'bg-steel' },
    { k: 'Personal spending', now: m.flexible_avg, goal: b.flex_max, rule: 'max 15%', over: b.flex_over > 0, bar: 'bg-steel' },
    { k: 'Emergency fund each month', now: null, goal: b.ef_monthly_min, rule: '10%, minimum', bar: 'bg-saffron' },
    { k: 'Investing', now: m.invest_monthly, goal: b.invest_max, rule: 'max 25%', bar: 'bg-brand' },
  ]
  return (
    <div className="space-y-4">
      {rows.map((r) => (
        <div key={r.k} className="text-sm">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <b className="text-ink">{r.k}</b>
            <span className="num text-muted">
              {r.now == null ? '' : <><span className="font-semibold text-ink">{rupee(r.now)}</span> now · </>}
              {r.rule} = {rupee(r.goal)}
            </span>
          </div>
          {r.now != null && (
            <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-track">
              <div
                className={`h-full rounded-full transition-all duration-500 ${r.over ? 'bg-saffron' : r.bar}`}
                style={{ width: `${Math.min(100, (r.now / (r.goal || 1)) * 100)}%` }}
              />
            </div>
          )}
        </div>
      ))}
      {b.needs_over > 0 && (
        <p className="tone-warn-box rounded-xl p-3 text-sm">
          Your food, rent and bills are {rupee(b.needs_over)} above 35%. Trim about {rupee(b.needs_step_per_month)} a month and you reach it in about 6 months.
        </p>
      )}
      {b.flex_banked > 0 && (
        <p className="tone-good-box rounded-xl p-3 text-sm">
          Unspent personal allowance built up over {b.flex_bank_months} months: <b>{rupee(b.flex_banked)}</b>. You can use it for something bigger.
        </p>
      )}
    </div>
  )
}
