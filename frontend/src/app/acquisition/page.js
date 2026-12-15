'use client'
import { useState } from 'react'
import Link from 'next/link'
import { ClipboardList } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Loading, Empty, Chip, Stat } from '@/components/ui'
import OnboardFlow from '@/components/OnboardFlow'
import { rupee, label, dateLabel, monthLabel } from '@/lib/format'

export default function Acquisition() {
  const { user } = useSession()
  const profile = useApi(`/profile/${user.id}`)
  const stmts = useApi(`/statements/${user.id}`)
  const [month, setMonth] = useState('')
  const txns = useApi(`/transactions/${user.id}?limit=200${month ? `&month=${month}` : ''}`)

  if (profile.loading || stmts.loading) return <Loading />
  if (profile.error) {
    return (
      <div className="space-y-6">
        <PageHead icon={ClipboardList} title="Statements" sub="The Acquisition agent needs your profile first." />
        <Empty>No profile yet. <Link className="font-semibold text-brand underline" href="/profile">Fill in your profile</Link> and add your first statements.</Empty>
      </div>
    )
  }
  const p = profile.data
  const months = [...new Set((stmts.data || []).flatMap((s) => [s.period_start.slice(0, 7), s.period_end.slice(0, 7)]))].sort()
  const reload = () => { profile.reload(); stmts.reload(); txns.reload() }

  return (
    <div className="space-y-6">
      <PageHead icon={ClipboardList} title="Statements" sub="Upload your statements from when you started earning, then one every month. Everything else is computed from them." />
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Persona" value={(p.persona || 'Not set').replace('The ', '')} tone="steel" hint={p.persona_reasons?.[0]} />
        <Stat label="Statements" value={stmts.data?.length || 0} tone={stmts.data?.length ? 'good' : 'neutral'} hint={months.length ? `${monthLabel(months[0])} to ${monthLabel(months[months.length - 1])}` : 'None yet'} />
        <Stat label="Months of data" value={p.signals?.months_of_data ?? 0} tone="warn" hint={`${p.signals?.tx_count ?? 0} transactions`} />
      </div>

      <Card title="Upload a statement" sub="Uses the profile you saved. Duplicate rows and files are ignored, so overlapping uploads are safe.">
        <OnboardFlow form={() => p.form} requireFiles buttonText="Upload and analyse" onDone={reload} />
      </Card>

      <Card title="Uploaded statements">
        {stmts.data?.length ? (
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="t w-full text-sm">
              <thead>
                <tr>
                  <th className="text-left">File</th>
                  <th className="text-left">Period</th>
                  <th className="text-right">Rows</th>
                  <th className="text-right">New</th>
                </tr>
              </thead>
              <tbody>
                {stmts.data.map((s) => (
                  <tr key={s.id}>
                    <td className="font-medium">{s.source_name}</td>
                    <td className="text-muted">{dateLabel(s.period_start)} to {dateLabel(s.period_end)}</td>
                    <td className="num text-right">{s.rows_total}</td>
                    <td className="num text-right font-semibold">{s.rows_new}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>No statements yet.</Empty>}
      </Card>

      <Card
        title="Transactions"
        right={
          <select className="input !w-44" value={month} onChange={(e) => setMonth(e.target.value)}>
            <option value="">All months</option>
            {months.map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
          </select>
        }
      >
        {txns.loading ? <Loading variant="inline" text="Loading transactions" /> : txns.data?.length ? (
          <div className="max-h-96 overflow-auto rounded-xl border border-line">
            <table className="t w-full text-sm">
              <thead className="sticky top-0 bg-surface">
                <tr>
                  <th className="text-left">Date</th>
                  <th className="text-left">Narration</th>
                  <th className="text-left">Category</th>
                  <th className="text-right">Debit</th>
                  <th className="text-right">Credit</th>
                </tr>
              </thead>
              <tbody>
                {txns.data.map((t) => (
                  <tr key={t.id}>
                    <td className="whitespace-nowrap text-muted">{dateLabel(t.txn_date)}</td>
                    <td className="font-medium">{t.narration}</td>
                    <td><Chip>{label(t.category)}</Chip></td>
                    <td className="num text-right">{t.debit ? rupee(t.debit) : ''}</td>
                    <td className="num text-right font-semibold text-ok">{t.credit ? rupee(t.credit) : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>No transactions.</Empty>}
      </Card>
    </div>
  )
}
