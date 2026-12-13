'use client'
import { useState } from 'react'
import { ChevronDown, ChevronUp, Info, Loader2, AlertCircle } from 'lucide-react'

export function PageHead({ icon: Icon, title, sub, right }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div className="flex items-start gap-3">
        {Icon && (
          <span className="mt-1 grid h-10 w-10 place-items-center rounded-xl bg-brand-soft text-brand">
            <Icon size={20} />
          </span>
        )}
        <div>
          <h1 className="text-3xl font-semibold leading-tight">{title}</h1>
          {sub && <p className="mt-1 max-w-2xl text-muted">{sub}</p>}
        </div>
      </div>
      {right}
    </div>
  )
}

export function Card({ title, sub, right, children, className = '' }) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || right) && (
        <header className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            {title && <h2 className="text-xl font-semibold">{title}</h2>}
            {sub && <p className="text-sm text-muted">{sub}</p>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, hint, tone }) {
  const color = tone === 'bad' ? 'text-danger' : tone === 'good' ? 'text-ok' : 'text-ink'
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className={`num mt-1 font-serif text-3xl font-semibold ${color}`}>{value}</div>
      {hint && <div className="mt-1 text-sm text-muted">{hint}</div>}
    </div>
  )
}

export function Chip({ children, tone = 'neutral' }) {
  const map = {
    neutral: 'bg-[#eee7d6] text-ink',
    good: 'bg-brand-soft text-brand',
    warn: 'bg-saffron-soft text-[#8a4d0e]',
    bad: 'bg-danger-soft text-danger',
  }
  return <span className={`chip ${map[tone]}`}>{children}</span>
}

export function Loading({ text = 'Loading' }) {
  return <div className="flex items-center gap-2 py-6 text-muted"><Loader2 className="animate-spin" size={18} />{text}</div>
}

export function ErrorBox({ error }) {
  if (!error) return null
  return (
    <div className="flex items-start gap-2 rounded-xl border border-danger bg-danger-soft p-3 text-sm text-danger">
      <AlertCircle size={16} className="mt-0.5 shrink-0" />{error.message || String(error)}
    </div>
  )
}

export function Empty({ children }) {
  return <p className="rounded-xl border border-dashed border-line bg-[#faf6ec] p-4 text-center text-muted">{children}</p>
}

export function WhyPanel({ title = 'Show the numbers', children }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-3 rounded-xl border border-line bg-[#faf6ec] px-3 py-2 text-sm">
      <button className="flex w-full items-center justify-between font-semibold text-brand" onClick={() => setOpen(!open)}>
        <span className="flex items-center gap-1.5"><Info size={14} />{title}</span>
        {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
      </button>
      {open && <div className="mt-2">{children}</div>}
    </div>
  )
}

export function Disclaimer() {
  return <p className="mt-6 text-xs text-muted">Educational guidance computed from your own data. Not investment, tax or legal advice.</p>
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1">{children}</div>
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  )
}
