'use client'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, statementForm } from '@/lib/api'
import { useSession } from '@/lib/session'
import { rupee, label, monthLabel, humanize } from '@/lib/format'
import FileDrop from './FileDrop'
import { Chip, ErrorBox } from './ui'

export function cleanForm(f) {
  const num = (v) => (v === '' || v === null || v === undefined ? undefined : Number(v))
  const strip = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== ''))
  return strip({
    name: f.name.trim(),
    city: f.city.trim(),
    employment_type: f.employment_type,
    earning_start_date: f.earning_start_date || undefined,
    supports_family: f.supports_family,
    dependants: Number(f.dependants) || 0,
    risk_comfort: f.risk_comfort,
    no_insurance: !!f.no_insurance,
    monthly_salary: Number(f.monthly_salary),
    expenses: f.expenses.filter((e) => e.label.trim() && e.amount_monthly !== '').map((e) => strip({ label: e.label.trim(), amount_monthly: Number(e.amount_monthly), type: e.type || undefined })),
    invests: f.invests && f.investments.length > 0,
    investments: f.investments.filter((i) => i.instrument).map((i) => strip({ instrument: i.instrument, platform: i.platform, amount_monthly: Number(i.amount_monthly) || 0, current_value: num(i.current_value), started_on: i.started_on, principal: num(i.principal), interest_rate: num(i.interest_rate), tenure_months: num(i.tenure_months) })),
    emergency_fund: { has_fund: f.emergency_fund.has_fund, amount: f.emergency_fund.has_fund ? Number(f.emergency_fund.amount) || 0 : 0, held_in: f.emergency_fund.held_in, started_on: f.emergency_fund.has_fund ? f.emergency_fund.started_on : undefined, per_month: f.emergency_fund.has_fund ? num(f.emergency_fund.per_month) : undefined },
    insurance: f.insurance.map((i) => strip({ type: i.type, cover_amount: num(i.cover_amount), premium: Number(i.premium) || 0, frequency: i.frequency, paid_via: i.paid_via, count: Number(i.count) || 1, started_on: i.started_on, term_years: num(i.term_years) })),
    loans: f.loans.filter((l) => l.type.trim()).map((l) => strip({ type: l.type.trim(), emi: Number(l.emi) || 0, outstanding: Number(l.outstanding) || 0, interest_rate: num(l.interest_rate), months_left: num(l.months_left), kind: l.kind || 'loan', principal: num(l.principal), tenure_months: num(l.tenure_months), started_on: l.started_on, instalments_paid: num(l.instalments_paid), confirmed: !!l.confirmed })),
    goals: f.goals.filter((g) => g.name.trim() && g.target_amount !== '').map((g) => strip({ name: g.name.trim(), target_amount: Number(g.target_amount), deadline: g.deadline || undefined })),
  })
}

export function Outcome({ result }) {
  if (!result) return null
  const r = result.result
  return (
    <div className="surface-box space-y-4 rounded-2xl p-4 sm:p-5">
      {result.warnings?.length > 0 && (
        <ul className="tone-warn-box list-disc rounded-xl p-3.5 pl-8 text-sm">
          {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
        </ul>
      )}
      {r?.persona && (
        <div className="flex flex-wrap items-center gap-2">
          <Chip tone="good">Persona: {r.persona.name}</Chip>
          {r.persona.reasons?.map((x, i) => <span key={i} className="text-sm text-muted">{x}</span>)}
        </div>
      )}
      {r?.statement_preview && (
        <p className="text-sm font-medium">Read {r.statement_preview.transactions} transactions from {r.statement_preview.from} to {r.statement_preview.to}.</p>
      )}
      {r?.needs_confirmation?.length > 0 && (
        <p className="text-sm text-muted">
          We guessed these labels as {r.needs_confirmation.map((x) => `${humanize(x.label)} (${humanize(x.suggested)})`).join(', ')}. Set the type on the profile page if that is wrong.
        </p>
      )}
      {r?.declared_vs_actual?.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="t w-full text-sm">
            <thead>
              <tr>
                <th className="text-left">Category</th>
                <th className="text-right">You said</th>
                <th className="text-right">Statements show</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {r.declared_vs_actual.map((d) => (
                <tr key={d.category}>
                  <td>{label(d.category)}</td>
                  <td className="num text-right">{rupee(d.declared)}</td>
                  <td className="num text-right">{rupee(d.actual_avg)}</td>
                  <td>{d.flagged && <Chip tone="warn">{d.difference_pct > 0 ? '+' : ''}{Math.round(d.difference_pct)}%</Chip>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {r?.profile?.insurance_gaps?.length > 0 && <p className="text-sm">{r.profile.insurance_gaps.join(' ')}</p>}
    </div>
  )
}

export default function OnboardFlow({ form, validate, buttonText = 'Save and read statements', requireFiles = false, onDone }) {
  const { user, refresh } = useSession()
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState(null)
  const [error, setError] = useState(null)
  const [more, setMore] = useState([])

  const finish = async (out, uploaded) => {
    setRes(out)
    if (out.status === 'ready') {
      toast.success('Done. Running your agents on the new data.')
      if (uploaded) {
        try { await api.post('/pipeline/run', { user_id: user.id }) } catch (e) { toast.error(e.message) }
      }
      await refresh()
      onDone?.(out)
    }
  }

  const start = async () => {
    setError(null)
    if (validate) {
      const msg = validate()
      if (msg) { setError(new Error(msg)); return }
    }
    if (requireFiles && !files.length) { setError(new Error('Choose at least one statement file.')); return }
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('user_id', user.id)
      await api.post('/consent', fd)
      const out = await api.post('/onboarding/start', statementForm(user.id, form(), files))
      await finish(out, files.length > 0)
      setFiles([])
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  const resume = async (action) => {
    setBusy(true)
    setError(null)
    try {
      const fd = new FormData()
      fd.append('thread_id', res.thread_id)
      fd.append('action', action)
      more.forEach((f) => fd.append('files', f))
      const out = await api.post('/onboarding/resume', fd)
      setMore([])
      await finish(out, true)
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <FileDrop files={files} setFiles={setFiles} />
      <ErrorBox error={error} />
      <button className="btn btn-primary" disabled={busy} onClick={start}>{busy ? 'Working on it' : buttonText}</button>

      {res?.status === 'invalid' && (
        <div className="tone-bad-box rounded-xl p-3.5 text-sm">
          <b>Some answers need fixing. Nothing was saved.</b>
          <ul className="mt-1.5 list-disc pl-5">{res.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </div>
      )}
      {res?.status === 'blocked' && (
        <p className="tone-warn-box rounded-xl p-3.5 text-sm">{res.messages?.join(' ')}</p>
      )}
      {res?.status === 'needs_input' && (
        <div className="tone-warn-box space-y-3 rounded-2xl p-4">
          <p className="font-semibold text-ink">{res.question?.message}</p>
          {res.question?.missing_months?.length > 0 && (
            <p className="text-sm text-saffron">Missing: {res.question.missing_months.map(monthLabel).join(', ')}</p>
          )}
          <FileDrop files={more} setFiles={setMore} />
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" disabled={busy || !more.length} onClick={() => resume('upload')}>Upload these</button>
            <button className="btn" disabled={busy} onClick={() => resume('continue')}>Continue without them</button>
          </div>
        </div>
      )}
      {res?.status === 'ready' && <Outcome result={res} />}
    </div>
  )
}
