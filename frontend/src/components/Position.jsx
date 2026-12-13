'use client'
import { rupee } from '@/lib/format'
import { Chip } from '@/components/ui'

const STATUS = { comfortable: ['good', 'Comfortable'], adequate: ['warn', 'Adequate'], thin: ['bad', 'Thin'] }

export function Funds({ p }) {
  const items = [
    ['In your bank account', p.bank_balance, 'From your latest statement'],
    ['Emergency fund', p.emergency_fund || null, p.emergency_held_in ? `Kept in ${p.emergency_held_in}` : 'As you told us'],
    ['Investments', p.invested_value || null, p.invested_known ? 'Current value you entered' : 'Add current values on your profile'],
  ]
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {items.map(([k, v, h]) => (
        <div key={k} className="rounded-xl border border-line bg-white p-4">
          <div className="label">{k}</div>
          <div className="num mt-1 text-2xl font-semibold">{v == null ? 'Not known' : rupee(v)}</div>
          <div className="mt-0.5 text-xs text-muted">{h}</div>
        </div>
      ))}
    </div>
  )
}

export function Scenarios({ p }) {
  const [a, b] = p.scenarios
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <div className="rounded-xl border border-line bg-white p-4">
        <div className="flex items-center justify-between gap-2"><b>{a.title}</b>{a.status && <Chip tone={STATUS[a.status][0]}>{STATUS[a.status][1]}</Chip>}</div>
        <div className="num mt-2 text-3xl font-semibold">{a.months == null ? 'Not known' : `${a.months} months`}</div>
        <p className="mt-1 text-sm text-muted">You could keep paying {rupee(a.basis)} a month of rent, bills, family support and EMIs from the {rupee(p.liquid)} you can reach quickly.</p>
      </div>
      <div className="rounded-xl border border-line bg-white p-4">
        <div className="flex items-center justify-between gap-2"><b>{b.title}</b>{b.ok != null && <Chip tone={b.ok ? 'good' : 'bad'}>{b.ok ? 'Covered' : 'Not covered'}</Chip>}</div>
        <div className="num mt-2 text-3xl font-semibold">{b.left_months == null ? 'Not known' : `${b.left_months} months left`}</div>
        <p className="mt-1 text-sm text-muted">{b.absorbable == null ? 'Needs a bank balance.' : `Paid from your own money and still keeping 3 months of commitments running, you can absorb up to ${rupee(b.absorbable)}.`}</p>
      </div>
    </div>
  )
}

export function Commitments({ streams }) {
  const list = (streams || []).filter((s) => s.kind !== 'insurance')
  if (!list.length) return null
  return (
    <ul className="divide-y divide-line text-sm">
      {list.map((s, i) => (
        <li key={i} className="flex flex-wrap items-center gap-2 py-2">
          <Chip tone={s.status === 'ended' ? 'neutral' : s.status === 'new' ? 'warn' : 'good'}>{s.kind === 'emi' ? 'EMI' : 'SIP'}</Chip>
          <span className="truncate">{s.label}</span>
          <span className="num ml-auto">{rupee(s.amount)}</span>
          <span className="w-44 text-right text-xs text-muted">{s.status === 'ended' ? `finished after ${s.last_month}` : s.status === 'new' ? 'started this month' : `running since ${s.first_month}`}</span>
        </li>
      ))}
    </ul>
  )
}
