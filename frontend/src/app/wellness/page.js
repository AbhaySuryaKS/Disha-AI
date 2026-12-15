'use client'
import { useState } from 'react'
import Link from 'next/link'
import { HeartPulse } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Stat, Loading, Empty, Chip, ErrorBox, Disclaimer } from '@/components/ui'
import ResultView from '@/components/ResultView'
import PlanActions from '@/components/PlanActions'
import Coach from '@/components/Coach'
import Transactions from '@/components/Transactions'
import Thresholds from '@/components/Thresholds'
import SalarySplit from '@/components/SalarySplit'
import { Funds, Scenarios } from '@/components/Position'
import { CategoryBars, IncomeSpend } from '@/components/SpendChart'
import { rupee, monthLabel, label, humanize } from '@/lib/format'

const PART_MAX = 20
const STATUS = {
  followed: ['good', 'Followed'],
  partly: ['warn', 'Partly followed'],
  not_followed: ['bad', 'Not followed'],
  not: ['bad', 'Not followed'],
  no_plan: ['neutral', 'No plan to review'],
}

function Planner({ onResult }) {
  const { user } = useSession()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const run = async (q) => {
    const message = (q ?? text).trim()
    if (!message) return
    setText(message)
    setBusy(true)
    try {
      onResult(await api.post('/ask', { user_id: user.id, message }))
    } catch (e) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title="Decide something" sub="Describe a decision or event in your own words. The advisor checks it against your real numbers and will tell you plainly if the answer is no.">
      <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); run() }}>
        <input
          className="input flex-1"
          maxLength={2000}
          placeholder="e.g. Can I afford a ₹25,000 phone next month or increase my SIP by ₹5,000?"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button className="btn btn-primary shrink-0" disabled={busy || !text.trim()}>{busy ? 'Thinking' : 'Ask'}</button>
      </form>
    </Card>
  )
}

export default function Wellness() {
  const { user } = useSession()
  const [pick, setPick] = useState(null)
  const sum = useApi(`/wellness/summary/${user.id}${pick ? `?month=${pick}` : ''}`)
  const rev = useApi(`/plan-reviews/${user.id}`)
  const [answer, setAnswer] = useState(null)

  if (sum.loading) return <Loading />
  if (sum.error) {
    return (
      <div className="space-y-6">
        <PageHead icon={HeartPulse} title="Financial Wellness" />
        <Empty>{sum.error.message} <Link className="font-semibold text-brand underline" href="/profile">Go to your profile</Link></Empty>
      </div>
    )
  }
  const { metrics: m, health, active_plan: plan, plan_month, months = [], month: shown, by_category = [], trend = [] } = sum.data
  const refresh = () => { sum.reload(); rev.reload() }
  const acceptOption = async (id, option) => {
    try { await api.post(`/plan-reviews/${id}/accept`, { option }); toast.success('New plan saved.'); refresh() } catch (e) { toast.error(e.message) }
  }

  return (
    <div className="space-y-6">
      <PageHead icon={HeartPulse} title="Financial Wellness" sub="Where you stand, what to do next, and an honest review of how last month went." />
      <Coach userId={user.id} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Health score" value={health.ready ? `${health.total}/100` : 'Not yet'} hint={health.ready ? undefined : 'Needs your full picture'} tone={health.ready ? (health.total >= 70 ? 'good' : health.total < 50 ? 'bad' : 'steel') : 'steel'} />
        <Stat label="Free cash flow" value={rupee(m.free_cash_flow)} hint="After fixed, EMI and usual flexible spend" tone={m.free_cash_flow > 0 ? 'good' : 'bad'} />
        <Stat label="Safe to save" value={rupee(m.safe_to_save)} hint="80% of free cash flow" tone="warn" />
        <Stat label="Money you can reach" value={m.liquid == null ? 'Unknown' : rupee(m.liquid)} hint={m.cover_months == null ? undefined : `Covers ${m.cover_months} months of commitments`} tone="steel" />
      </div>

      <Card title="Where you stand" sub="Real money from your latest statement and what you told DISHA, not a target.">
        <Funds p={m.position} />
      </Card>

      <Card title="Can you survive a shock?" sub="Two tests on the money you can reach.">
        <Scenarios p={m.position} />
      </Card>

      <Card title="Your salary split" sub="DISHA's rules for everyone: 35% needs, up to 15% personal spending, 10% emergency fund every month, up to 25% investing.">
        <SalarySplit m={m} />
      </Card>

      <Card
        title="Where the money went"
        right={months.length > 0 && (
          <select className="input !w-44 !py-1.5" value={shown || ''} onChange={(e) => setPick(e.target.value)}>
            {months.map((x) => <option key={x} value={x}>{monthLabel(x)}</option>)}
          </select>
        )}
      >
        <div className="grid gap-6 lg:grid-cols-2">
          <div>
            <div className="label mb-3">Spending by category, {shown ? monthLabel(shown) : ''}</div>
            <CategoryBars rows={by_category} />
          </div>
          <div>
            <div className="label mb-3 flex items-center gap-3">
              <span>Last months</span>
              <span className="inline-flex items-center gap-1 text-[11px] normal-case tracking-normal text-muted">
                <span className="inline-block h-2.5 w-2.5 rounded-xs bg-brand" /> Income
              </span>
              <span className="inline-flex items-center gap-1 text-[11px] normal-case tracking-normal text-muted">
                <span className="inline-block h-2.5 w-2.5 rounded-xs bg-saffron" /> Spend
              </span>
            </div>
            <IncomeSpend rows={trend} />
          </div>
        </div>
        <details className="surface-box mt-5 rounded-xl p-3.5">
          <summary className="cursor-pointer text-sm font-semibold text-brand">Check and correct categories</summary>
          <p className="my-2 text-sm text-muted">If a transaction is labelled wrongly, change it. DISHA fixes every similar one and remembers it for future statements.</p>
          <Transactions month={shown} onChanged={refresh} />
        </details>
      </Card>

      <Card title="Health score parts">
        {!health.ready ? (
          <p className="text-sm">
            DISHA gives a score only once it can see your whole position. Still needed: <b>{health.missing.join('; ')}</b>.{' '}
            <Link className="font-semibold text-brand underline" href="/profile">Add it on your profile</Link>.
          </p>
        ) : (
          <div className="space-y-3">
            {Object.entries(health.parts).map(([k, v], idx) => (
              <div key={k} className="flex items-center gap-3 text-sm">
                <span className="w-44 shrink-0 font-medium text-muted">{humanize(k)}</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-track">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${idx % 2 === 0 ? 'bg-brand' : 'bg-steel'}`}
                    style={{ width: `${Math.min(100, (v / PART_MAX) * 100)}%` }}
                  />
                </div>
                <span className="num w-16 text-right font-semibold">{Math.round(v)}/{PART_MAX}</span>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card title={`Plan for ${monthLabel(plan_month)}`} sub="Limits for flexible spending, a transfer to savings and your SIP.">
        {plan ? (
          <div className="grid gap-6 md:grid-cols-2">
            <div>
              <div className="label mb-2">Flexible limits</div>
              <table className="t w-full text-sm">
                <tbody>
                  {Object.entries(plan.limits).map(([k, v]) => (
                    <tr key={k}><td>{label(k)}</td><td className="num text-right font-semibold">{rupee(v)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <div className="label mb-2">Transfers</div>
              <table className="t w-full text-sm">
                <tbody>
                  <tr><td>Save ({humanize(plan.savings_purpose || 'savings')})</td><td className="num text-right font-semibold">{rupee(plan.savings_target)}</td></tr>
                  <tr><td>SIP</td><td className="num text-right font-semibold">{rupee(plan.sip_target)}</td></tr>
                  {plan.recovery_target > 0 && <tr><td>Recovery</td><td className="num text-right font-semibold">{rupee(plan.recovery_target)}</td></tr>}
                  <tr><td>Expected income</td><td className="num text-right font-semibold">{rupee(plan.income_expected)}</td></tr>
                </tbody>
              </table>
              <p className="mt-2.5 text-xs text-muted">Version {plan.version}. Next month&apos;s statement shows whether you followed it.</p>
            </div>
          </div>
        ) : <Empty>No plan saved yet. Upload a statement on the Statements page.</Empty>}
      </Card>

      <Card title="Plan reviews">
        {rev.error && <ErrorBox error={rev.error} />}
        {rev.data?.length ? (
          <ul className="space-y-3">
            {[...rev.data].reverse().map((r) => {
              const [tone, text] = STATUS[r.status] || ['neutral', humanize(r.status)]
              return (
                <li key={r.id} className="surface-box rounded-xl p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <b className="font-serif text-base">{monthLabel(r.month)}</b>
                    <Chip tone={tone}>{text}</Chip>
                    {r.score != null && <span className="num text-sm font-medium text-muted">{Math.round(r.score)}/100</span>}
                    {r.streak > 0 && <Chip tone="good">Streak {r.streak}</Chip>}
                  </div>
                  <p className="mt-1.5 text-sm leading-relaxed">{r.message}</p>
                  {r.options && !r.accepted_option && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {Object.entries(r.options).map(([k, o]) => (
                        <button key={k} className="btn" onClick={() => acceptOption(r.id, k)}>
                          {o.label || humanize(k)}
                        </button>
                      ))}
                    </div>
                  )}
                  {r.accepted_option && <p className="mt-2 text-xs text-muted">You chose: {humanize(r.accepted_option)}</p>}
                </li>
              )
            })}
          </ul>
        ) : <Empty>Reviews start after your second monthly statement.</Empty>}
      </Card>

      <Planner onResult={(o) => { setAnswer(o); refresh() }} />
      {answer && (
        <Card title="Your plan">
          <ResultView result={answer.result} answer={answer.answer} />
          <PlanActions key={answer.plan_id} planId={answer.plan_id} result={answer.result} onChange={refresh} />
        </Card>
      )}
      <Thresholds />
      <Disclaimer />
    </div>
  )
}
