'use client'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Chip, Loading } from '@/components/ui'
import { rupee, label, dateLabel } from '@/lib/format'

export default function Transactions({ month, onChanged }) {
  const { user } = useSession()
  const tx = useApi(month ? `/transactions/${user.id}?month=${month}&limit=60` : null)
  const cats = useApi('/categories')
  const [busy, setBusy] = useState(null)

  const fix = async (t, category) => {
    setBusy(t.id)
    try {
      const r = await api.post(`/transactions/${t.id}/category`, { user_id: user.id, category, remember: true })
      toast.success(r.updated > 1 ? `Updated ${r.updated} similar transactions and I will remember this.` : 'Updated. I will remember this.')
      tx.reload()
      onChanged?.()
    } catch (e) { toast.error(e.message) } finally { setBusy(null) }
  }

  if (tx.loading) return <Loading />
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-card">
      <table className="t w-full text-sm">
        <thead>
          <tr>
            <th>Date</th>
            <th>Narration</th>
            <th className="text-right">Amount</th>
            <th>Category</th>
          </tr>
        </thead>
        <tbody>
          {(tx.data || []).map((t) => (
            <tr key={t.id}>
              <td className="whitespace-nowrap text-muted">{dateLabel(t.txn_date)}</td>
              <td className="max-w-xs truncate font-medium" title={t.narration}>{t.narration}</td>
              <td className={`num text-right font-semibold ${t.credit > 0 ? 'text-ok' : 'text-ink'}`}>
                {t.credit > 0 ? '+' : '-'}{rupee(t.credit > 0 ? t.credit : t.debit)}
              </td>
              <td>
                <div className="flex items-center gap-2">
                  <select
                    className="input !w-auto !py-1 !text-xs"
                    disabled={busy === t.id}
                    value={t.category}
                    onChange={(e) => fix(t, e.target.value)}
                  >
                    {[...new Set([t.category, ...(cats.data || [])])].map((c) => <option key={c} value={c}>{label(c)}</option>)}
                  </select>
                  {t.category_source === 'user' && <Chip tone="good">Yours</Chip>}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!tx.data?.length && <p className="p-4 text-sm text-muted">No transactions for this month.</p>}
    </div>
  )
}
