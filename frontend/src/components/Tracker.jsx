'use client'
import { Card, Chip } from './ui'
import { rupee, monthLabel } from '@/lib/format'

const row = (x) => {
  if (x.kind === 'emergency_fund') return [`${rupee(x.amount)} saved`, x.started_on ? `started ${monthLabel(x.started_on)}, ${x.months_running} months ago` : 'start month not set']
  if (x.kind === 'loan' || x.kind === 'emi') return [x.status === 'ended' ? `finished ${monthLabel(x.ends_on)}` : `EMI ${rupee(x.emi)}, ${x.months_left} left, ${rupee(x.outstanding)} to pay`,
    x.paid_amount != null ? `paid ${rupee(x.paid_amount)} (${x.instalments_paid} of ${x.instalments_total})${x.confirmed ? '' : ', assumed'}` : 'add start month to track']
  if (x.kind === 'insurance') return [`${rupee(x.premium)} ${x.frequency}${x.cover ? `, cover ${rupee(x.cover)}` : ''}`, x.premium_paid != null ? `${rupee(x.premium_paid)} paid over ${x.payments_made} payments` : 'add start month to track']
  return [x.monthly ? `${rupee(x.monthly)} a month` : 'one-time', x.current_value ? `worth ${rupee(x.current_value)}${x.matures_on ? `, matures ${monthLabel(x.matures_on)}` : ''}` : '']
}

export default function Tracker({ data }) {
  if (!data) return null
  const rows = [...data.items, ...data.life_events.map((l) => ({ kind: 'life', name: l.title || 'Life event', status: l.status === 'cancelled' ? 'cancelled' : 'active', life: l }))]
  if (!rows.length && !data.goals.length) return null
  return (
    <Card title="Everything DISHA is tracking" sub="Updates itself as months pass. Loans, EMIs and policies drop off when they end.">
      <ul className="divide-y divide-line text-sm">
        {rows.map((x, i) => {
          const [a, b] = x.kind === 'life' ? [x.status === 'cancelled' ? `cancelled (${x.life.cancelled?.mode === 'revert' ? 'undone' : 'stopped'})` : 'plan approved', ''] : row(x)
          return (
            <li key={i} className="flex flex-wrap items-center gap-2 py-2">
              <b className="capitalize">{x.name}</b><Chip tone={x.status === 'active' ? 'good' : 'neutral'}>{x.status}</Chip>
              <span>{a}</span><span className="ml-auto text-xs text-muted">{b}</span>
            </li>
          )
        })}
        {data.goals.map((g) => <li key={`g${g.id}`} className="flex flex-wrap items-center gap-2 py-2"><b>{g.name}</b><Chip tone={g.status === 'active' ? 'good' : 'neutral'}>{g.status}</Chip><span>target {rupee(g.target_amount)}, saved {rupee(g.saved_amount || 0)}</span></li>)}
      </ul>
    </Card>
  )
}
