'use client'
import { useState } from 'react'
import { CheckCheck, Clock, History, SlidersHorizontal } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Loading, Stat, Chip, Empty, ErrorBox, WhyPanel } from '@/components/ui'
import ResultView from '@/components/ResultView'
import PlanActions from '@/components/PlanActions'
import Details from '@/components/Details'
import { humanize, when } from '@/lib/format'

const TONE = {
  proposed: 'warn',
  accepted: 'good',
  active: 'good',
  declined: 'neutral',
  superseded: 'neutral',
  cancelled: 'neutral',
  applied: 'good',
  scheduled: 'warn',
}
const live = (p) => p.status === 'accepted' || p.status === 'active'

export default function Approvals() {
  const { user } = useSession()
  const plans = useApi(`/plans/${user.id}?status=all`)
  const audit = useApi(`/audit/${user.id}?limit=100`)
  const track = useApi(`/commitments/${user.id}`)
  const [asking, setAsking] = useState(null)
  const [tab, setTab] = useState('all')

  if (plans.loading) return <Loading />
  const pending = (plans.data || []).filter((p) => p.status === 'proposed')
  const past = (plans.data || []).filter((p) => p.status !== 'proposed')
  const edits = track.data?.edits || []
  const logs = audit.data || []

  const reload = () => { plans.reload(); audit.reload(); track.reload() }
  const cancel = async (id, mode) => {
    try { await api.post(`/plans/${id}/cancel`, { mode }); setAsking(null); reload() } catch (e) { toast.error(e.message) }
  }
  const undo = async (id) => {
    try { await api.post(`/profile/edit/${id}/cancel?user_id=${user.id}`); reload() } catch (e) { toast.error(e.message) }
  }

  const tabs = [
    ['all', 'All activity', pending.length + past.length + edits.length + logs.length],
    ['pending', 'Waiting', pending.length],
    ['decided', 'Decided', past.length],
    ['edits', 'Your changes', edits.length],
    ['audit', 'Audit log', logs.length],
  ]

  const show = (key) => tab === 'all' || tab === key

  return (
    <div className="space-y-6">
      <PageHead
        icon={CheckCheck}
        title="Approvals & Log"
        sub="DISHA proposes and you decide. Nothing is applied to your plan until you approve it, and every decision is logged. DISHA never moves money."
      />
      <ErrorBox error={plans.error} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Waiting for decision" value={pending.length} tone={pending.length ? 'warn' : 'steel'} hint="Proposed plans needing sign-off" />
        <Stat label="Decided plans" value={past.length} tone={past.length ? 'good' : 'neutral'} hint="Approved, declined, or stopped" />
        <Stat label="Profile changes" value={edits.length} tone="warn" hint="Scheduled or applied figure edits" />
        <Stat label="Audit events" value={logs.length} tone="steel" hint="Full trail of agent actions" />
      </div>

      <div className="surface-box flex flex-wrap gap-1.5 rounded-2xl p-1.5">
        {tabs.map(([k, lbl, count]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold transition ${
              tab === k ? 'bg-card text-ink shadow-xs' : 'text-muted hover:text-ink'
            }`}
          >
            <span>{lbl}</span>
            <span className={`num rounded-full px-2 py-0.5 text-[11px] ${tab === k ? 'bg-brand-soft text-brand' : 'bg-track text-muted'}`}>
              {count}
            </span>
          </button>
        ))}
      </div>

      {tab === 'all' && pending.length === 0 && past.length === 0 && edits.length === 0 && logs.length === 0 && (
        <Empty>No approvals, profile edits, or audit events recorded yet.</Empty>
      )}

      {show('pending') && (
        pending.length > 0 ? (
          <Card
            title="Waiting for your decision"
            sub="Review the numbers below before approving or declining."
            right={<Chip tone="warn">{pending.length} pending</Chip>}
          >
            <ul className="space-y-4">
              {pending.map((p) => (
                <li key={p.id} className="surface-box rounded-2xl border-l-[3px] border-l-saffron p-4 sm:p-5">
                  <div className="mb-3 flex flex-wrap items-center gap-2 border-b border-line/60 pb-2.5">
                    <Clock size={16} className="text-saffron" />
                    <b className="font-serif text-base text-ink">{humanize(p.type)} plan</b>
                    <Chip tone="warn">Pending</Chip>
                    <span className="ml-auto text-xs text-muted">{when(p.created_at)}</span>
                  </div>
                  <ResultView result={p.result} />
                  <PlanActions planId={p.id} result={p.result} onChange={reload} />
                </li>
              ))}
            </ul>
          </Card>
        ) : tab === 'pending' ? (
          <Empty>No pending proposals waiting for your decision.</Empty>
        ) : null
      )}

      {show('decided') && (
        past.length > 0 ? (
          <Card title="Decided plans" sub="Plans you approved, declined, or cancelled.">
            <ul className="space-y-2.5 text-sm">
              {past.map((p) => (
                <li key={p.id} className="surface-box rounded-xl p-3.5">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <b className="text-ink">{humanize(p.type)} plan</b>
                    <Chip tone={TONE[p.status]}>{humanize(p.status)}</Chip>
                    {p.result?.cancelled && (
                      <span className="text-xs text-muted">
                        {p.result.cancelled.mode === 'revert' ? 'Undone, including past months' : 'Stopped from now on'}
                      </span>
                    )}
                    <span className="ml-auto text-xs text-muted">{when(p.created_at)}</span>
                    {live(p) && asking !== p.id && <button className="btn !py-1 !text-xs" onClick={() => setAsking(p.id)}>Cancel</button>}
                  </div>
                  {asking === p.id && (
                    <div className="mt-3 rounded-xl border border-line bg-card p-3.5">
                      <p className="mb-2.5 font-medium">Stop it from now on, or also undo what it changed in earlier months?</p>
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
          </Card>
        ) : tab === 'decided' ? (
          <Empty>No decided plans yet.</Empty>
        ) : null
      )}

      {show('edits') && (
        edits.length > 0 ? (
          <Card
            title="Your changes"
            sub="Figures you changed from a date. Undo puts the earlier figure back."
            right={<SlidersHorizontal size={16} className="text-muted" />}
          >
            <ul className="space-y-2.5 text-sm">
              {edits.slice().reverse().map((e) => (
                <li key={e.id} className="surface-box flex flex-wrap items-center gap-2.5 rounded-xl p-3.5">
                  <b>{humanize(e.label)}</b>
                  <Chip tone={TONE[e.status]}>{humanize(e.status)}</Chip>
                  <span className="text-muted">
                    {Object.entries(e.changes).map(([k, v]) => `${humanize(k)}: ${e.previous[k] ?? 'Not set'} → ${v}`).join(', ')} from {e.effective_from}
                  </span>
                  {(e.status === 'applied' || e.status === 'scheduled') && (
                    <button className="btn ml-auto !py-1 !text-xs" onClick={() => undo(e.id)}>
                      {e.status === 'scheduled' ? 'Cancel' : 'Undo'}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        ) : tab === 'edits' ? (
          <Empty>No scheduled or applied profile edits yet.</Empty>
        ) : null
      )}

      {show('audit') && (
        logs.length > 0 ? (
          <Card
            title="Audit log"
            sub="Chronological record of everything the agents did on your account."
            right={<History size={16} className="text-muted" />}
          >
            <ol className="relative space-y-3 border-l-2 border-line pl-4 text-sm">
              {logs.map((a) => (
                <li key={a.id} className="surface-box relative rounded-xl p-3.5">
                  <span className="absolute -left-[23px] top-4 h-3 w-3 rounded-full border-2 border-card bg-steel" />
                  <div className="flex flex-wrap items-center gap-2">
                    <Chip tone="steel">{humanize(a.agent)}</Chip>
                    <b className="text-ink">{humanize(a.action)}</b>
                    <span className="ml-auto text-xs text-muted">{when(a.created_at)}</span>
                  </div>
                  {a.detail && typeof a.detail === 'object' && Object.keys(a.detail).length > 0 && (
                    <WhyPanel title="Event details"><Details data={a.detail} /></WhyPanel>
                  )}
                </li>
              ))}
            </ol>
          </Card>
        ) : tab === 'audit' ? (
          <Empty>No audit events recorded yet.</Empty>
        ) : null
      )}
    </div>
  )
}
