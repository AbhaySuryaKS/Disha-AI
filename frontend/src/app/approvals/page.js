'use client'
import { CheckCheck } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Loading, Empty, Chip, ErrorBox, WhyPanel } from '@/components/ui'
import ResultView from '@/components/ResultView'
import PlanActions from '@/components/PlanActions'
import Details from '@/components/Details'
import { humanize, when } from '@/lib/format'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useState } from 'react'

const TONE = { proposed: 'warn', accepted: 'good', active: 'good', declined: 'neutral', superseded: 'neutral', cancelled: 'neutral', applied: 'good', scheduled: 'warn' }
const live = (p) => p.status === 'accepted' || p.status === 'active'

export default function Approvals() {
  const { user } = useSession()
  const plans = useApi(`/plans/${user.id}?status=all`)
  const audit = useApi(`/audit/${user.id}?limit=100`)
  const track = useApi(`/commitments/${user.id}`)
  const [asking, setAsking] = useState(null)
  if (plans.loading) return <Loading />
  const pending = (plans.data || []).filter((p) => p.status === 'proposed')
  const past = (plans.data || []).filter((p) => p.status !== 'proposed')
  const reload = () => { plans.reload(); audit.reload(); track.reload() }
  const cancel = async (id, mode) => {
    try { await api.post(`/plans/${id}/cancel`, { mode }); setAsking(null); reload() } catch (e) { toast.error(e.message) }
  }
  const undo = async (id) => {
    try { await api.post(`/profile/edit/${id}/cancel?user_id=${user.id}`); reload() } catch (e) { toast.error(e.message) }
  }
  const edits = track.data?.edits || []

  return (
    <div className="space-y-6">
      <PageHead icon={CheckCheck} title="Approvals" sub="DISHA proposes and you decide. Nothing is applied to your plan until you approve it, and every decision is logged. DISHA never moves money. You make the transfer yourself and the next statement confirms it." />
      <ErrorBox error={plans.error} />
      {pending.length > 0 && <Card title="Waiting for your decision">
        {pending.length ? (
          <ul className="space-y-4">
            {pending.map((p) => (
              <li key={p.id} className="rounded-xl border border-saffron bg-saffron-soft p-3">
                <div className="mb-1 flex items-center gap-2"><b>{humanize(p.type)} plan</b><span className="text-xs text-muted">{when(p.created_at)}</span></div>
                <ResultView result={p.result} />
                <PlanActions planId={p.id} result={p.result} onChange={reload} />
              </li>
            ))}
          </ul>
        ) : null}
      </Card>}
      {past.length > 0 && <Card title="Decided">
        <ul className="divide-y divide-line text-sm">
          {past.map((p) => (
            <li key={p.id} className="py-2">
              <div className="flex flex-wrap items-center gap-2"><b>{humanize(p.type)} plan</b><Chip tone={TONE[p.status]}>{humanize(p.status)}</Chip>
                {p.result?.cancelled && <span className="text-xs text-muted">{p.result.cancelled.mode === 'revert' ? 'undone, including past months' : 'stopped from now on'}</span>}
                <span className="ml-auto text-xs text-muted">{when(p.created_at)}</span>
                {live(p) && asking !== p.id && <button className="btn" onClick={() => setAsking(p.id)}>Cancel</button>}
              </div>
              {asking === p.id && (
                <div className="mt-2 rounded-xl border border-line bg-[#faf6ec] p-3">
                  <p className="mb-2">Stop it from now on, or also undo what it changed in earlier months?</p>
                  <div className="flex flex-wrap gap-2">
                    <button className="btn btn-primary" onClick={() => cancel(p.id, 'stop')}>Stop from now</button>
                    <button className="btn" onClick={() => cancel(p.id, 'revert')}>Undo earlier months too</button>
                    <button className="btn" onClick={() => setAsking(null)}>Keep it</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>}
      {edits.length > 0 && <Card title="Your changes" sub="Figures you changed from a date. Undo puts the earlier figure back.">
        <ul className="divide-y divide-line text-sm">
          {edits.slice().reverse().map((e) => (
            <li key={e.id} className="flex flex-wrap items-center gap-2 py-2">
              <b className="capitalize">{e.label}</b><Chip tone={TONE[e.status]}>{humanize(e.status)}</Chip>
              <span>{Object.entries(e.changes).map(([k, v]) => `${humanize(k)}: ${e.previous[k] ?? 'not set'} to ${v}`).join(', ')} from {e.effective_from}</span>
              {(e.status === 'applied' || e.status === 'scheduled') && <button className="btn ml-auto" onClick={() => undo(e.id)}>{e.status === 'scheduled' ? 'Cancel' : 'Undo'}</button>}
            </li>
          ))}
        </ul>
      </Card>}
      {audit.data?.length > 0 && <Card title="Audit log" sub="Everything the agents did on your account.">
        {audit.data?.length ? (
          <ul className="divide-y divide-line text-sm">
            {audit.data.map((a) => (
              <li key={a.id} className="py-2">
                <div className="flex flex-wrap items-center gap-2"><Chip>{humanize(a.agent)}</Chip><b>{humanize(a.action)}</b><span className="ml-auto text-xs text-muted">{when(a.created_at)}</span></div>
                {a.detail && typeof a.detail === 'object' && Object.keys(a.detail).length > 0 && <WhyPanel title="Details"><Details data={a.detail} /></WhyPanel>}
              </li>
            ))}
          </ul>
        ) : null}
      </Card>}
    </div>
  )
}
