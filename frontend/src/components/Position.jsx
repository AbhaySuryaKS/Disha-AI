'use client'
import { Landmark, Shield, TrendingUp } from 'lucide-react'
import { humanize, rupee } from '@/lib/format'
import { Chip } from '@/components/ui'

const STATUS = { comfortable: ['good', 'Comfortable'], adequate: ['warn', 'Adequate'], thin: ['bad', 'Thin'] }

export function Funds({ p }) {
  const items = [
    {
      label: 'In your bank account',
      value: p.bank_balance,
      hint: 'From your latest statement',
      icon: Landmark,
      iconTone: 'tone-good-box text-brand',
      bar: 'bg-brand/75',
    },
    {
      label: 'Emergency fund',
      value: p.emergency_fund || null,
      hint: p.emergency_held_in ? `Kept in ${humanize(p.emergency_held_in)}` : 'As you told us',
      icon: Shield,
      iconTone: 'tone-warn-box text-saffron',
      bar: 'bg-saffron/75',
    },
    {
      label: 'Investments',
      value: p.invested_value || null,
      hint: p.invested_known ? 'Current value you entered' : 'Add current values on your profile',
      icon: TrendingUp,
      iconTone: 'tone-steel-box text-steel',
      bar: 'bg-steel/75',
    },
  ]
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      {items.map(({ label: lbl, value, hint, icon: Icon, iconTone, bar }) => (
        <div key={lbl} className="card card-interactive relative overflow-hidden p-5">
          <span className={`absolute inset-x-0 top-0 h-[2.5px] ${bar}`} />
          <div className="flex items-center justify-between gap-2">
            <div className="label">{lbl}</div>
            <span className={`grid h-8 w-8 place-items-center rounded-lg ${iconTone}`}>
              <Icon size={16} />
            </span>
          </div>
          <div className="num mt-2.5 font-serif text-[1.95rem] font-semibold leading-none tracking-tight text-ink">
            {value == null ? <span className="text-xl text-muted">Not known</span> : rupee(value)}
          </div>
          <div className="mt-2 text-xs text-muted">{hint}</div>
        </div>
      ))}
    </div>
  )
}

export function Scenarios({ p }) {
  const [a, b] = p.scenarios
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="surface-box rounded-xl border-l-[3px] border-l-steel p-5">
        <div className="flex items-center justify-between gap-2">
          <b className="text-[15px]">{a.title}</b>
          {a.status && <Chip tone={STATUS[a.status][0]}>{STATUS[a.status][1]}</Chip>}
        </div>
        <div className="num mt-2.5 font-serif text-[1.95rem] font-semibold leading-none text-steel">
          {a.months == null ? 'Not known' : `${a.months} months`}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          You could keep paying {rupee(a.basis)} a month of rent, bills, family support and EMIs from the {rupee(p.liquid)} you can reach quickly.
        </p>
      </div>
      <div className="surface-box rounded-xl border-l-[3px] border-l-brand p-5">
        <div className="flex items-center justify-between gap-2">
          <b className="text-[15px]">{b.title}</b>
          {b.ok != null && <Chip tone={b.ok ? 'good' : 'bad'}>{b.ok ? 'Covered' : 'Not covered'}</Chip>}
        </div>
        <div className="num mt-2.5 font-serif text-[1.95rem] font-semibold leading-none text-brand">
          {b.left_months == null ? 'Not known' : `${b.left_months} months left`}
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          {b.absorbable == null
            ? 'Needs a bank balance.'
            : `Paid from your own money and still keeping 3 months of commitments running, you can absorb up to ${rupee(b.absorbable)}.`}
        </p>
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
        <li key={i} className="flex flex-wrap items-center gap-2.5 py-2.5">
          <Chip tone={s.status === 'ended' ? 'neutral' : s.status === 'new' ? 'warn' : s.kind === 'emi' ? 'steel' : 'good'}>
            {s.kind === 'emi' ? 'EMI' : 'SIP'}
          </Chip>
          <span className="min-w-0 flex-1 truncate font-medium">{humanize(s.label)}</span>
          <span className="num font-semibold text-ink">{rupee(s.amount)}</span>
          <span className="w-full text-xs text-muted sm:w-44 sm:text-right">
            {s.status === 'ended'
              ? `Finished after ${s.last_month}`
              : s.status === 'new'
                ? 'Started this month'
                : `Running since ${s.first_month}`}
          </span>
        </li>
      ))}
    </ul>
  )
}
