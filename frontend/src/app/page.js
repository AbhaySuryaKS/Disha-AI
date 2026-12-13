'use client'
import Link from 'next/link'
import { Upload } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, Loading, ErrorBox, Disclaimer, Chip } from '@/components/ui'
import Tracker from '@/components/Tracker'
import Coach from '@/components/Coach'
import AdoptionTimeline from '@/components/AdoptionTimeline'
import { Funds, Scenarios, Commitments } from '@/components/Position'
import { rupee, monthLabel, dateLabel } from '@/lib/format'

const KIND = { ended: 'good', started: 'warn', large_spend: 'bad', balance_drop: 'bad' }

export default function Home() {
  const { user } = useSession()
  const { data: d, loading, error } = useApi(`/dashboard/${user.id}`)
  const tl = useApi(`/engagement/timeline/${user.id}`)
  const track = useApi(`/commitments/${user.id}`)
  if (loading) return <Loading />
  if (error) return <ErrorBox error={error} />

  if (!d.onboarded || !d.statements) {
    return (
      <div className="mx-auto max-w-2xl py-10 text-center">
        <p className="label">Hello, {user.name}</p>
        <h1 className="mt-2 text-5xl font-semibold leading-tight">Know what you can safely save, spend and invest.</h1>
        <p className="mx-auto mt-4 max-w-xl text-lg text-muted">DISHA reads the bank statements you upload and works out your real position. No bank login, no payment access.</p>
        <div className="mt-6 flex justify-center">
          <Link href={d.onboarded ? '/acquisition' : '/profile'} className="btn btn-primary !px-5 !py-3 !text-base"><Upload size={17} />{d.onboarded ? 'Upload your statements' : 'Start with your profile'}</Link>
        </div>
      </div>
    )
  }

  const m = d.metrics, p = m.position, pr = d.profile || {}
  const [ly, lm] = d.last_statement.split('-').map(Number)
  const nextKey = lm === 12 ? `${ly + 1}-01` : `${ly}-${String(lm + 1).padStart(2, '0')}`
  const now = new Date()
  const behind = nextKey < `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`

  return (
    <div className="space-y-6">
      <div>
        <p className="label">Hello, {user.name}</p>
        <h1 className="text-4xl font-semibold">Your money, as of {monthLabel(d.last_statement)}</h1>
        <p className="mt-1 text-sm text-muted">{[pr.city, pr.employment, pr.dependants ? `${pr.dependants} dependants` : null, pr.salary ? `salary ${rupee(pr.salary)}` : null, pr.earning_since ? `earning since ${dateLabel(pr.earning_since)}` : null].filter(Boolean).join('  ·  ')}</p>
      </div>

      {behind && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-saffron bg-[#fff6e5] p-3 text-sm">
          <Upload size={16} className="text-brand" />
          <span>Upload <b>{monthLabel(nextKey)}</b> to keep everything current.</span>
          <Link href="/acquisition" className="btn btn-primary ml-auto">Upload now</Link>
        </div>
      )}

      <Funds p={p} />

      {m.changes?.length > 0 && (
        <Card title="What changed in your latest statement">
          <ul className="space-y-2 text-sm">
            {m.changes.map((c, i) => <li key={i} className="flex gap-2"><Chip tone={KIND[c.kind]}>{c.kind === 'ended' ? 'Finished' : c.kind === 'started' ? 'New' : 'Check'}</Chip><span>{c.text}</span></li>)}
          </ul>
        </Card>
      )}

      <Card title="If things go wrong" sub="Two tests on the money you can actually reach right now."><Scenarios p={p} /></Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Monthly picture">
          <table className="t w-full text-sm"><tbody>
            <tr><td>Income</td><td className="num text-right">{rupee(m.income)}</td></tr>
            <tr><td>Food, rent, bills and family</td><td className="num text-right">{rupee(m.fixed_total)}</td></tr>
            <tr><td>EMIs running</td><td className="num text-right">{rupee(m.emi_total)}</td></tr>
            <tr><td>Investing (SIPs running)</td><td className="num text-right">{rupee(m.invest_monthly)}</td></tr>
            <tr><td>Personal spending</td><td className="num text-right">{rupee(m.flexible_avg)}</td></tr>
            <tr><td><b>Left over</b></td><td className={`num text-right font-semibold ${m.free_cash_flow < 0 ? 'text-danger' : ''}`}>{rupee(m.free_cash_flow)}</td></tr>
          </tbody></table>
          <p className="mt-2 text-xs text-muted">Safe to save each month: <b>{rupee(m.safe_to_save)}</b></p>
        </Card>
        <Card title="Running EMIs and SIPs" sub="Followed from each statement. When one stops appearing, DISHA drops it."><Commitments streams={m.streams} />{!m.streams?.some((s) => s.kind !== 'insurance') && <p className="text-sm text-muted">None found in your statements.</p>}</Card>
      </div>

      <Tracker data={track.data} />

      {d.health?.ready && <Card title="Financial health" right={<Link href="/wellness" className="text-sm font-semibold text-brand underline">Details</Link>}><div className="num text-4xl font-semibold">{d.health.total}<span className="text-lg text-muted">/100</span></div></Card>}
      {tl.data && tl.data.done < tl.data.total && <Card title="Your first six months"><AdoptionTimeline data={tl.data} compact /></Card>}
      <Coach userId={user.id} />
      <Disclaimer />
    </div>
  )
}
