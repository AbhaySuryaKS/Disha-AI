'use client'
import { useCallback, useEffect, useState } from 'react'
import { UserRound, Plus, Trash2, ShieldCheck, KeyRound, Eye, EyeOff } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { label } from '@/lib/format'
import { Card, PageHead, Field, Loading, ErrorBox } from '@/components/ui'
import ChangeFrom from '@/components/ChangeFrom'
import OnboardFlow, { cleanForm } from '@/components/OnboardFlow'

const EMPTY = {
  name: '',
  city: '',
  employment_type: 'salaried',
  earning_start_date: '',
  supports_family: false,
  dependants: 0,
  risk_comfort: 'medium',
  monthly_salary: '',
  expenses: [{ label: 'Rent', amount_monthly: '', type: '' }],
  invests: false,
  investments: [],
  emergency_fund: { has_fund: false, amount: '', held_in: 'Savings' },
  insurance: [],
  loans: [],
  goals: [],
}

const INSTRUMENTS = ['sip', 'mutual_fund', 'stocks', 'fd', 'rd', 'ppf', 'nps', 'gold', 'other']
const INSURANCE = ['health', 'term_life', 'vehicle', 'parents_health', 'home', 'other']

const capWord = (s) => (typeof s === 'string' && s.trim() ? s.trim().charAt(0).toUpperCase() + s.trim().slice(1) : s)

function Rows({ title, items, setItems, blank, render, addText }) {
  return (
    <div>
      <div className="mb-2.5 flex items-center justify-between">
        <span className="label">{title}</span>
        <button type="button" className="btn !py-1.5 !text-xs" onClick={() => setItems([...items, blank])}>
          <Plus size={14} />{addText}
        </button>
      </div>
      <div className="space-y-2.5">
        {items.map((it, i) => (
          <div key={i} className="surface-box flex flex-wrap items-end gap-2.5 rounded-xl p-3">
            {render(it, (patch) => setItems(items.map((x, j) => (j === i ? { ...x, ...patch } : x))))}
            <button type="button" className="btn !p-2 text-muted hover:text-danger" aria-label="Remove" onClick={() => setItems(items.filter((_, j) => j !== i))}>
              <Trash2 size={15} />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

const Num = ({ v, on, ph, w = 'w-28' }) => <input className={`input ${w}`} type="number" min="0" placeholder={ph} value={v} onChange={(e) => on(e.target.value)} />

export default function Profile() {
  const { user, logout } = useSession()
  const [f, setF] = useState(null)
  const [saved, setSaved] = useState(false)
  const set = (patch) => setF((x) => ({ ...x, ...patch }))

  const [loadError, setLoadError] = useState(null)
  const load = useCallback(() => {
    api.get(`/profile/${user.id}`).then((p) => {
      const form = p.form
      setSaved(true)
      setLoadError(null)
      const ef = { ...EMPTY.emergency_fund, ...form.emergency_fund }
      setF({
        ...EMPTY,
        ...form,
        name: form.name || '',
        city: form.city || '',
        earning_start_date: form.earning_start_date || '',
        emergency_fund: { ...ef, held_in: ef.held_in ? capWord(ef.held_in) : 'Savings' },
        expenses: (form.expenses || []).map((e) => ({ type: '', ...e, label: capWord(e.label) })),
        investments: form.investments || [],
        insurance: form.insurance || [],
        loans: form.loans || [],
        goals: (form.goals || []).map((g) => ({ deadline: '', ...g })),
      })
    }).catch((e) => (e.status === 404 ? setF({ ...EMPTY, name: user.name }) : setLoadError(e)))
  }, [user.id, user.name])
  useEffect(() => { load() }, [load])

  const [moved, setMoved] = useState(0)
  useEffect(() => { api.get(`/wellness/summary/${user.id}`).then((r) => setMoved(r.metrics?.transferred_to_savings || 0)).catch(() => {}) }, [user.id])

  if (loadError) return <div className="space-y-3"><ErrorBox error={loadError} /><button className="btn" onClick={load}>Try again</button></div>
  if (!f) return <Loading />

  const validate = () => {
    if (!f.name.trim() || !f.city.trim()) return 'Name and city are required.'
    if (!(Number(f.monthly_salary) > 0)) return 'Enter your monthly in-hand salary.'
    const open = f.loans.find((l) => l.started_on && Number(l.principal) > 0 && !l.confirmed)
    if (open) return `Check the paid-so-far figure for "${open.type || 'your loan'}" and confirm it.`
    return null
  }

  const wipe = async () => {
    if (!confirm('This deletes your account and every row of your data. Continue?')) return
    await api.del(`/me/${user.id}`)
    toast.success('All your data was deleted.')
    logout()
  }

  return (
    <div className="space-y-6">
      <PageHead
        icon={UserRound}
        title="Your profile"
        sub="The Acquisition agent starts here. Tell it who you are, then add statements. Saving again updates the profile."
      />

      <div className="card flex items-start gap-3.5 border-l-[3px] border-l-brand p-4 text-sm">
        <span className="tone-good-box grid h-9 w-9 shrink-0 place-items-center rounded-xl text-brand">
          <ShieldCheck size={18} />
        </span>
        <div>
          <div className="font-semibold text-ink">Consent &amp; privacy</div>
          <p className="mt-0.5 text-muted">
            Saving this form records your consent that DISHA reads your form answers and the statements you upload, to compute plans and alerts. It never connects to your bank or moves money. You can delete everything below at any time.
          </p>
        </div>
      </div>

      {saved && <ChangeFrom userId={user.id} form={f} onDone={load} />}
      {saved && <SalaryUpdate userId={user.id} current={f.monthly_salary} onDone={(v) => set({ monthly_salary: v })} />}

      <Card title="About you">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Name"><input className="input" placeholder="Your full name" value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label="City"><input className="input" placeholder="e.g. Bengaluru" value={f.city} onChange={(e) => set({ city: e.target.value })} /></Field>
          <Field label="Work type">
            <select className="input" value={f.employment_type} onChange={(e) => set({ employment_type: e.target.value })}>
              {['salaried', 'business', 'freelance', 'student'].map((x) => <option key={x} value={x}>{label(x)}</option>)}
            </select>
          </Field>
          <Field label="Monthly in-hand income (₹)"><Num w="w-full" ph="e.g. 60000" v={f.monthly_salary} on={(v) => set({ monthly_salary: v })} /></Field>
          <Field label="Started earning on" hint="Leave blank if you are not sure"><input className="input" type="date" value={f.earning_start_date} onChange={(e) => set({ earning_start_date: e.target.value })} /></Field>
          <Field label="Comfort with risk">
            <select className="input" value={f.risk_comfort} onChange={(e) => set({ risk_comfort: e.target.value })}>
              {['low', 'medium', 'high'].map((x) => <option key={x} value={x}>{label(x)}</option>)}
            </select>
          </Field>
          <label className="flex items-center gap-2 pt-2 text-sm font-semibold">
            <input type="checkbox" checked={f.supports_family} onChange={(e) => set({ supports_family: e.target.checked })} />
            I support my family financially
          </label>
          <Field label="People who depend on you"><Num w="w-full" v={f.dependants} on={(v) => set({ dependants: v })} /></Field>
        </div>
      </Card>

      <Card title="Monthly expenses" sub="Leave Type on Auto and DISHA decides Fixed or Flexible.">
        <Rows
          items={f.expenses}
          setItems={(x) => set({ expenses: x })}
          blank={{ label: '', amount_monthly: '', type: '' }}
          addText="Add expense"
          render={(it, up) => (
            <>
              <Field label="What"><input className="input !w-44" placeholder="e.g. Rent" value={it.label} onChange={(e) => up({ label: e.target.value })} /></Field>
              <Field label="₹ a month"><Num ph="0" v={it.amount_monthly} on={(v) => up({ amount_monthly: v })} /></Field>
              <Field label="Type">
                <select className="input !w-28" value={it.type || ''} onChange={(e) => up({ type: e.target.value })}>
                  <option value="">Auto</option>
                  <option value="fixed">Fixed</option>
                  <option value="flexible">Flexible</option>
                </select>
              </Field>
            </>
          )}
        />
      </Card>

      <Card title="Savings, insurance and loans">
        <div className="space-y-6">
          <div className="surface-box grid gap-3 rounded-xl p-4 sm:grid-cols-3">
            <label className="flex items-center gap-2 text-sm font-semibold sm:col-span-3">
              <input type="checkbox" checked={f.emergency_fund.has_fund} onChange={(e) => set({ emergency_fund: { ...f.emergency_fund, has_fund: e.target.checked } })} />
              I have an emergency fund
            </label>
            {f.emergency_fund.has_fund && (
              <>
                <Field
                  label="Total saved so far (₹), not per month"
                  hint={moved > 0 ? `Your statements show about ₹${Math.round(moved).toLocaleString('en-IN')} moved to savings or investments. If that is your emergency fund, enter it.` : undefined}
                >
                  <Num w="w-full" v={f.emergency_fund.amount} on={(v) => set({ emergency_fund: { ...f.emergency_fund, amount: v } })} />
                </Field>
                <Field label="Or saved every month (₹), from the start month" hint="Fill this if you put the same amount aside each month. The total is worked out from the start month.">
                  <Num w="w-full" v={f.emergency_fund.per_month ?? ''} on={(v) => set({ emergency_fund: { ...f.emergency_fund, per_month: v } })} />
                </Field>
                <Field label="Started saving in"><input className="input" type="month" value={f.emergency_fund.started_on || ''} onChange={(e) => set({ emergency_fund: { ...f.emergency_fund, started_on: e.target.value } })} /></Field>
                <Field label="Kept in"><input className="input" placeholder="e.g. Savings" value={f.emergency_fund.held_in} onChange={(e) => set({ emergency_fund: { ...f.emergency_fund, held_in: e.target.value } })} /></Field>
              </>
            )}
          </div>

          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={f.invests} onChange={(e) => set({ invests: e.target.checked })} />
            I already invest
          </label>
          {f.invests && (
            <Rows
              title="Investments"
              items={f.investments}
              setItems={(x) => set({ investments: x })}
              blank={{ instrument: 'sip', platform: '', amount_monthly: '' }}
              addText="Add investment"
              render={(it, up) => (
                <>
                  <Field label="Type"><select className="input !w-36" value={it.instrument} onChange={(e) => up({ instrument: e.target.value })}>{INSTRUMENTS.map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
                  <Field label="Platform"><input className="input !w-36" placeholder="e.g. Zerodha" value={it.platform || ''} onChange={(e) => up({ platform: e.target.value })} /></Field>
                  <Field label="₹ a month"><Num v={it.amount_monthly} on={(v) => up({ amount_monthly: v })} /></Field>
                  <Field label="Worth today (₹)"><Num v={it.current_value ?? ''} on={(v) => up({ current_value: v })} /></Field>
                  <Field label="Started in"><input className="input !w-40" type="month" value={it.started_on || ''} onChange={(e) => up({ started_on: e.target.value })} /></Field>
                  {it.instrument === 'fd' && (
                    <>
                      <Field label="Amount put in (₹)"><Num v={it.principal ?? ''} on={(v) => up({ principal: v })} /></Field>
                      <Field label="Rate %"><Num w="!w-20" v={it.interest_rate ?? ''} on={(v) => up({ interest_rate: v })} /></Field>
                      <Field label="Months"><Num w="!w-20" v={it.tenure_months ?? ''} on={(v) => up({ tenure_months: v })} /></Field>
                    </>
                  )}
                </>
              )}
            />
          )}

          <Rows
            title="Insurance"
            items={f.insurance}
            setItems={(x) => set({ insurance: x })}
            blank={{ type: 'health', premium: '', frequency: 'yearly', paid_via: 'self', cover_amount: '' }}
            addText="Add policy"
            render={(it, up) => (
              <>
                <Field label="Type"><select className="input !w-36" value={it.type} onChange={(e) => up({ type: e.target.value })}>{INSURANCE.map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
                <Field label="Premium (₹)"><Num v={it.premium} on={(v) => up({ premium: v })} /></Field>
                <Field label="Paid"><select className="input !w-28" value={it.frequency} onChange={(e) => up({ frequency: e.target.value })}>{['monthly', 'quarterly', 'yearly'].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
                <Field label="Paid by"><select className="input !w-40" value={it.paid_via} onChange={(e) => up({ paid_via: e.target.value })}>{['self', 'salary_deduction', 'both'].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
                <Field label="Cover (₹)"><Num v={it.cover_amount ?? ''} on={(v) => up({ cover_amount: v })} /></Field>
                <Field label="Started in"><input className="input !w-40" type="month" value={it.started_on || ''} onChange={(e) => up({ started_on: e.target.value })} /></Field>
                <Field label="Term (years)"><Num w="!w-20" v={it.term_years ?? ''} on={(v) => up({ term_years: v })} /></Field>
              </>
            )}
          />

          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={!!f.no_insurance} onChange={(e) => set({ no_insurance: e.target.checked })} />
            I have no insurance
          </label>

          <Rows
            title="Loans and EMIs"
            items={f.loans}
            setItems={(x) => set({ loans: x })}
            blank={{ kind: 'loan', type: '', principal: '', interest_rate: '', tenure_months: '', started_on: '', emi: '' }}
            addText="Add loan or EMI"
            render={(it, up) => <LoanRow it={it} up={up} />}
          />

          <Rows
            title="Goals"
            items={f.goals}
            setItems={(x) => set({ goals: x })}
            blank={{ name: '', target_amount: '', deadline: '' }}
            addText="Add goal"
            render={(it, up) => (
              <>
                <Field label="Goal"><input className="input !w-44" placeholder="e.g. Home down payment" value={it.name} onChange={(e) => up({ name: e.target.value })} /></Field>
                <Field label="Target (₹)"><Num v={it.target_amount} on={(v) => up({ target_amount: v })} /></Field>
                <Field label="By"><input className="input !w-40" type="date" value={it.deadline || ''} onChange={(e) => up({ deadline: e.target.value })} /></Field>
              </>
            )}
          />
        </div>
      </Card>

      <Card
        title={saved ? 'Save changes and add statements' : 'Save and add your first statements'}
        sub="Add statements from when you started earning, or whatever you have. You can add the rest later on the Statements page."
      >
        <OnboardFlow form={() => cleanForm(f)} validate={validate} onDone={() => setSaved(true)} />
      </Card>

      <ChangePassword />

      <Card
        className="border-l-[3px] border-l-danger"
        title="Delete my data"
        sub="Removes your account, profile, statements, transactions, plans, alerts, notifications and chat history."
      >
        <button className="btn btn-danger" onClick={wipe}>Delete everything</button>
      </Card>
    </div>
  )
}

function ChangePassword() {
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (next.length < 8) { toast.error('New password must be at least 8 characters.'); return }
    if (next !== confirmPw) { toast.error('New passwords do not match.'); return }
    setBusy(true)
    try {
      await api.post('/auth/change-password', { current_password: cur, new_password: next })
      setCur(''); setNext(''); setConfirmPw('')
      toast.success('Password updated.')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card
      title="Account security"
      sub="Update your sign-in password at any time."
      right={
        <span className="tone-good-box grid h-9 w-9 place-items-center rounded-xl text-brand">
          <KeyRound size={17} />
        </span>
      }
    >
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-3">
        <Field label="Current password">
          <input className="input" type={show ? 'text' : 'password'} required value={cur} onChange={(e) => setCur(e.target.value)} />
        </Field>
        <Field label="New password" hint="At least 8 characters">
          <input className="input" type={show ? 'text' : 'password'} required minLength={8} value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <Field label="Confirm new password">
          <div className="relative">
            <input className="input pr-10" type={show ? 'text' : 'password'} required minLength={8} value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} />
            <button
              type="button"
              onClick={() => setShow(!show)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted hover:text-ink"
              aria-label={show ? 'Hide passwords' : 'Show passwords'}
            >
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
        </Field>
        <div className="sm:col-span-3">
          <button className="btn btn-primary" disabled={busy || !cur || !next || !confirmPw}>
            {busy ? 'Updating' : 'Change password'}
          </button>
        </div>
      </form>
    </Card>
  )
}

function LoanRow({ it, up }) {
  const [m, setM] = useState(null)
  const [other, setOther] = useState('')
  const change = (patch) => { setM(null); up({ ...patch, confirmed: false, instalments_paid: '' }) }
  const ready = Number(it.principal) > 0 && Number(it.tenure_months) > 0 && it.started_on
  const check = async (paid) => {
    try {
      setM(await api.post('/commitments/check', { ...it, instalments_paid: paid === undefined ? undefined : paid }))
    } catch (e) { toast.error(e.message) }
  }
  return (
    <div className="w-full space-y-2.5">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Type"><select className="input !w-56" value={it.kind || 'loan'} onChange={(e) => change({ kind: e.target.value })}><option value="loan">{label('loan')}</option><option value="emi">{label('emi')}</option></select></Field>
        <Field label="Name"><input className="input !w-36" placeholder="e.g. Home loan" value={it.type} onChange={(e) => up({ type: e.target.value })} /></Field>
        <Field label="Amount taken (₹)"><Num v={it.principal ?? ''} on={(v) => change({ principal: v })} /></Field>
        <Field label="Rate % a year"><Num w="!w-24" v={it.interest_rate ?? ''} on={(v) => change({ interest_rate: v })} /></Field>
        <Field label="Months"><Num w="!w-20" v={it.tenure_months ?? ''} on={(v) => change({ tenure_months: v })} /></Field>
        <Field label="Started in"><input className="input !w-40" type="month" value={it.started_on || ''} onChange={(e) => change({ started_on: e.target.value })} /></Field>
        <Field label="EMI (₹), blank = calculate"><Num v={it.emi ?? ''} on={(v) => change({ emi: v })} /></Field>
        <button type="button" className="btn" disabled={!ready} onClick={() => check(undefined)}>Check what I have paid</button>
      </div>
      {m && (
        <div className="rounded-xl border border-line bg-card p-3.5 text-sm">
          <p>
            Taking one instalment a month from the month after it started ({m.basis}): <b>{m.instalments_paid} of {m.instalments_total}</b> paid, about <b>₹{m.paid_amount.toLocaleString('en-IN')}</b> so far (₹{m.interest_paid.toLocaleString('en-IN')} of it interest). EMI ₹{m.emi.toLocaleString('en-IN')}. Still to pay <b>₹{m.outstanding.toLocaleString('en-IN')}</b>, {m.months_left} months, ending {m.ends_on}.
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-primary" onClick={() => { up({ confirmed: true, instalments_paid: m.instalments_paid }); setM(null) }}>Yes, this is right</button>
            <span className="text-muted">or I have paid</span>
            <input className="input !w-24" type="number" min="0" max={m.instalments_total} value={other} onChange={(e) => setOther(e.target.value)} />
            <span className="text-muted">instalments</span>
            <button type="button" className="btn" disabled={other === ''} onClick={() => check(Number(other))}>Recalculate</button>
          </div>
        </div>
      )}
      {it.confirmed && !m && <p className="text-xs font-medium text-brand">Confirmed: {it.instalments_paid} instalments paid.</p>}
    </div>
  )
}

function SalaryUpdate({ userId, current, onDone }) {
  const [amount, setAmount] = useState('')
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const [hist, setHist] = useState([])
  useEffect(() => { api.get(`/salary-history/${userId}`).then(setHist).catch(() => {}) }, [userId])
  const go = async () => {
    try {
      const r = await api.post('/profile/salary', { user_id: userId, amount: Number(amount), effective_from: date })
      setHist(r.history); onDone(r.new); setAmount('')
      toast.success('Salary updated. Ask the CA how to use the extra money.')
    } catch (e) { toast.error(e.message) }
  }
  return (
    <Card title="Change your salary" sub="Got a hike or a new job? Update it here, then ask the CA how to split the difference. A later statement will confirm it.">
      <div className="flex flex-wrap items-end gap-3">
        <Field label={`New in-hand salary (now ${current || 'not set'})`}><input className="input !w-44" type="number" min="1" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="From"><input className="input !w-40" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <button className="btn btn-primary" disabled={!(Number(amount) > 0)} onClick={go}>Update salary</button>
        <a className="btn" href="/ask">Plan the hike</a>
      </div>
      {hist.length > 1 && <p className="mt-3 text-xs text-muted">History: {hist.map((h) => `${h.effective_from?.slice(0, 10)}: ₹${Math.round(h.amount).toLocaleString('en-IN')}`).join('  ›  ')}</p>}
    </Card>
  )
}
