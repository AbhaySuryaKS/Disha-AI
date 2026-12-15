'use client'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { label, humanize } from '@/lib/format'
import { Card, Field } from './ui'

const FIELDS = {
  emergency_fund: [['amount', 'Total saved (₹)'], ['per_month', 'Saved every month (₹)']],
  investments: [['amount_monthly', '₹ a month'], ['current_value', 'Worth today (₹)']],
  insurance: [['premium', 'Premium (₹)'], ['cover_amount', 'Cover (₹)']],
  loans: [['emi', 'EMI (₹)'], ['interest_rate', 'Rate %']],
}

export default function ChangeFrom({ userId, form, onDone }) {
  const targets = [
    ...(form.emergency_fund?.has_fund ? [{ key: 'emergency_fund', section: 'emergency_fund', index: null, label: 'Emergency fund' }] : []),
    ...(form.investments || []).map((x, i) => ({ key: `i${i}`, section: 'investments', index: i, label: `Investment: ${label(x.instrument)}${x.platform ? ` (${x.platform})` : ''}` })),
    ...(form.insurance || []).map((x, i) => ({ key: `s${i}`, section: 'insurance', index: i, label: `Insurance: ${label(x.type)}` })),
    ...(form.loans || []).map((x, i) => ({ key: `l${i}`, section: 'loans', index: i, label: `Loan: ${humanize(x.type)}` })),
  ]
  const [key, setKey] = useState(targets[0]?.key)
  const [field, setField] = useState(null)
  const [value, setValue] = useState('')
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const t = targets.find((x) => x.key === key)
  if (!t) return null
  const fields = FIELDS[t.section]
  const f = field && fields.some(([k]) => k === field) ? field : fields[0][0]

  const go = async () => {
    try {
      await api.post('/profile/edit', { user_id: userId, section: t.section, index: t.index, changes: { [f]: Number(value) }, effective_from: date })
      toast.success(date > new Date().toISOString().slice(0, 10) ? 'Scheduled. It starts on that date.' : 'Changed from that date.')
      setValue('')
      onDone?.()
    } catch (e) { toast.error(e.message) }
  }
  return (
    <Card title="Change a fund, saving or payment from a date" sub="The new figure counts from the date you pick. A later date is scheduled and starts by itself. You can undo it under Approvals.">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="What">
          <select className="input !w-60" value={key} onChange={(e) => { setKey(e.target.value); setField(null) }}>
            {targets.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
          </select>
        </Field>
        <Field label="Which figure">
          <select className="input !w-44" value={f} onChange={(e) => setField(e.target.value)}>
            {fields.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label="New value"><input className="input !w-32" type="number" min="0" value={value} onChange={(e) => setValue(e.target.value)} /></Field>
        <Field label="From"><input className="input !w-40" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <button className="btn btn-primary" disabled={value === ''} onClick={go}>Apply</button>
      </div>
    </Card>
  )
}
