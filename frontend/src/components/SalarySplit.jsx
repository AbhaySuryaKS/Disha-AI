'use client'
import { rupee } from '@/lib/format'

export default function SalarySplit({ m }) {
  const b = m?.budget
  if (!b || !m.income) return null
  const rows = [
    { k: 'Food, rent, bills', now: b.needs_actual, goal: b.needs_target, rule: '35%', over: b.needs_over > 0 },
    { k: 'Personal spending', now: m.flexible_avg, goal: b.flex_max, rule: 'max 15%', over: b.flex_over > 0 },
    { k: 'Emergency fund each month', now: null, goal: b.ef_monthly_min, rule: '10%, minimum' },
    { k: 'Investing', now: m.invest_monthly, goal: b.invest_max, rule: 'max 25%' },
  ]
  return (
    <div className="space-y-3">
      {rows.map((r) => (
        <div key={r.k} className="text-sm">
          <div className="flex flex-wrap justify-between"><b>{r.k}</b><span className="num text-muted">{r.now == null ? '' : `${rupee(r.now)} now, `}{r.rule} = {rupee(r.goal)}</span></div>
          {r.now != null && <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-[#eee7d6]"><div className={`h-full ${r.over ? 'bg-saffron' : 'bg-brand'}`} style={{ width: `${Math.min(100, (r.now / (r.goal || 1)) * 100)}%` }} /></div>}
        </div>
      ))}
      {b.needs_over > 0 && <p className="text-sm text-muted">Your food, rent and bills are {rupee(b.needs_over)} above 35%. Trim about {rupee(b.needs_step_per_month)} a month and you reach it in about 6 months.</p>}
      {b.flex_banked > 0 && <p className="text-sm text-muted">Unspent personal allowance built up over {b.flex_bank_months} months: <b>{rupee(b.flex_banked)}</b>. You can use it for something bigger.</p>}
    </div>
  )
}
