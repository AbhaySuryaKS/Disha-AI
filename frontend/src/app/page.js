'use client'
import Link from 'next/link'
import { ArrowRight, FileSpreadsheet, MessageCircle, ShieldCheck, Upload } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, Loading, ErrorBox, Disclaimer, Chip } from '@/components/ui'
import { DishaMark } from '@/components/Logo'
import Tracker from '@/components/Tracker'
import Coach from '@/components/Coach'
import AdoptionTimeline from '@/components/AdoptionTimeline'
import { Funds, Scenarios, Commitments } from '@/components/Position'
import { rupee, monthLabel, dateLabel, label } from '@/lib/format'

const KIND = { ended: 'good', started: 'warn', large_spend: 'bad', balance_drop: 'bad' }

export default function Home() {
  const { user } = useSession()
  const { data: d, loading, error } = useApi(`/dashboard/${user.id}`)
  const tl = useApi(`/engagement/timeline/${user.id}`)
  const track = useApi(`/commitments/${user.id}`)
  if (loading) return <Loading variant="dashboard" text="Loading your financial position" />
  if (error) return <ErrorBox error={error} />

  if (!d.onboarded || !d.statements) {
    return (
      <div className="animate-fade-up mx-auto max-w-4xl py-6">
        <div className="hero-ledger rounded-3xl p-8 sm:p-12">
          <div className="inline-flex items-center gap-2.5 rounded-full border border-white/20 bg-white/10 px-3.5 py-1 text-xs font-semibold uppercase tracking-[0.08em] text-white/90">
            <DishaMark size={20} variant="light" />
            Hello, {user.name}
          </div>
          <h1 className="mt-4 max-w-2xl font-serif text-4xl font-semibold leading-tight text-white sm:text-5xl">
            Know what you can safely save, spend and invest.
          </h1>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-white/80 sm:text-lg">
            DISHA reads the bank statements you upload and works out your real position. No bank login, no payment access.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link
              href={d.onboarded ? '/acquisition' : '/profile'}
              className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-sm font-bold text-[#142a26] shadow-sm transition hover:bg-[#f2f4ef]"
            >
              <Upload size={17} />
              {d.onboarded ? 'Upload your statements' : 'Start with your profile'}
              <ArrowRight size={16} />
            </Link>
          </div>
        </div>

        <div className="mt-6 grid gap-4 sm:grid-cols-3">
          <div className="card p-5">
            <span className="surface-box grid h-9 w-9 place-items-center rounded-xl text-brand">
              <FileSpreadsheet size={18} />
            </span>
            <h2 className="mt-3 font-serif text-lg font-semibold">1. Profile &amp; statements</h2>
            <p className="mt-1 text-sm text-muted">Share your salary, commitments, and upload CSV, Excel, or PDF statements.</p>
          </div>
          <div className="card p-5">
            <span className="surface-box grid h-9 w-9 place-items-center rounded-xl text-saffron">
              <ShieldCheck size={18} />
            </span>
            <h2 className="mt-3 font-serif text-lg font-semibold">2. Automatic audit</h2>
            <p className="mt-1 text-sm text-muted">DISHA tracks EMIs, SIPs, cash buffer, and flags anomalies automatically.</p>
          </div>
          <div className="card p-5">
            <span className="surface-box grid h-9 w-9 place-items-center rounded-xl text-ink">
              <MessageCircle size={18} />
            </span>
            <h2 className="mt-3 font-serif text-lg font-semibold">3. Ask your CA</h2>
            <p className="mt-1 text-sm text-muted">Test life decisions against your real numbers before committing money.</p>
          </div>
        </div>
      </div>
    )
  }

  const m = d.metrics, p = m.position, pr = d.profile || {}
  const [ly, lm] = d.last_statement.split('-').map(Number)
  const nextKey = lm === 12 ? `${ly + 1}-01` : `${ly}-${String(lm + 1).padStart(2, '0')}`
  const now = new Date()
  const behind = nextKey < `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  const metaParts = [
    pr.city,
    pr.employment ? label(pr.employment) : null,
    pr.dependants ? `${pr.dependants} dependants` : null,
    pr.salary ? `Salary ${rupee(pr.salary)}` : null,
    pr.earning_since ? `Earning since ${dateLabel(pr.earning_since)}` : null,
  ].filter(Boolean)

  return (
    <div className="animate-fade-up space-y-6">
      <div className="border-b border-line pb-5">
        <p className="label">Hello, {user.name}</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight sm:text-4xl">
          Your money, as of {monthLabel(d.last_statement)}
        </h1>
        {metaParts.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {metaParts.map((item, idx) => (
              <Chip key={item} tone={idx === 1 ? 'good' : idx === 2 ? 'warn' : idx === 0 ? 'steel' : 'neutral'}>{item}</Chip>
            ))}
          </div>
        )}
      </div>

      {behind && (
        <div className="card flex flex-wrap items-center gap-3 border-l-[3px] border-l-saffron p-4 text-sm">
          <span className="tone-warn-box grid h-9 w-9 shrink-0 place-items-center rounded-xl text-saffron">
            <Upload size={17} />
          </span>
          <span className="text-ink">
            Upload <b>{monthLabel(nextKey)}</b> to keep everything current.
          </span>
          <Link href="/acquisition" className="btn btn-primary ml-auto">Upload now</Link>
        </div>
      )}

      <Funds p={p} />

      {m.changes?.length > 0 && (
        <Card title="What changed in your latest statement">
          <ul className="space-y-2.5 text-sm">
            {m.changes.map((c, i) => (
              <li key={i} className="surface-box flex items-start gap-2.5 rounded-xl px-3.5 py-2.5">
                <Chip tone={KIND[c.kind]}>{c.kind === 'ended' ? 'Finished' : c.kind === 'started' ? 'New' : 'Check'}</Chip>
                <span className="pt-0.5">{c.text}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="If things go wrong" sub="Two tests on the money you can actually reach right now.">
        <Scenarios p={p} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Monthly picture" sub="Recurring inflows, commitments, and what remains.">
          <table className="t w-full text-sm">
            <tbody>
              <tr><td className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-brand" />Income</td><td className="num text-right font-semibold text-ok">{rupee(m.income)}</td></tr>
              <tr><td className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-steel" />Food, rent, bills and family</td><td className="num text-right">{rupee(m.fixed_total)}</td></tr>
              <tr><td className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-saffron" />EMIs running</td><td className="num text-right">{rupee(m.emi_total)}</td></tr>
              <tr><td className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-brand/60" />Investing (SIPs running)</td><td className="num text-right">{rupee(m.invest_monthly)}</td></tr>
              <tr><td className="flex items-center gap-2"><span className="h-2 w-2 rounded-full bg-muted/50" />Personal spending</td><td className="num text-right">{rupee(m.flexible_avg)}</td></tr>
              <tr className="bg-surface">
                <td className="font-semibold text-ink">Left over</td>
                <td className={`num text-right text-base font-bold ${m.free_cash_flow < 0 ? 'text-danger' : 'text-brand'}`}>
                  {rupee(m.free_cash_flow)}
                </td>
              </tr>
            </tbody>
          </table>
          <div className="surface-box mt-3 flex items-center justify-between rounded-xl px-3.5 py-2.5 text-xs">
            <span className="font-semibold text-muted">Safe to save each month</span>
            <b className="num text-sm text-brand">{rupee(m.safe_to_save)}</b>
          </div>
        </Card>

        <Card title="Running EMIs and SIPs" sub="Followed from each statement. When one stops appearing, DISHA drops it.">
          <Commitments streams={m.streams} />
          {!m.streams?.some((s) => s.kind !== 'insurance') && (
            <p className="surface-box rounded-xl border-dashed p-4 text-center text-sm text-muted">
              None found in your statements.
            </p>
          )}
        </Card>
      </div>

      <Tracker data={track.data} />

      {d.health?.ready && (
        <Card
          title="Financial health"
          right={<Link href="/wellness" className="inline-flex items-center gap-1 text-sm font-semibold text-brand hover:underline">Details <ArrowRight size={14} /></Link>}
        >
          <div className="flex flex-wrap items-center gap-4">
            <div className="num font-serif text-4xl font-semibold text-ink">
              {d.health.total}<span className="text-lg font-normal text-muted">/100</span>
            </div>
            <div className="h-2.5 min-w-[180px] flex-1 overflow-hidden rounded-full bg-track">
              <div
                className="h-full rounded-full bg-brand transition-all duration-500"
                style={{ width: `${Math.min(100, d.health.total)}%` }}
              />
            </div>
          </div>
        </Card>
      )}

      {tl.data && tl.data.done < tl.data.total && (
        <Card title="Your first six months">
          <AdoptionTimeline data={tl.data} compact />
        </Card>
      )}

      <Coach userId={user.id} />
      <Disclaimer />
    </div>
  )
}
