'use client'
import { useState } from 'react'
import { ChevronDown, ChevronUp, Info, AlertCircle } from 'lucide-react'

export function PageHead({ icon: Icon, title, sub, right }) {
  return (
    <div className="mb-8 flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5">
      <div className="flex items-start gap-3.5">
        {Icon && (
          <span className="tone-steel-box mt-0.5 grid h-11 w-11 shrink-0 place-items-center rounded-xl text-steel">
            <Icon size={20} strokeWidth={1.85} />
          </span>
        )}
        <div>
          <h1 className="text-3xl font-semibold leading-tight tracking-tight sm:text-[2.05rem]">{title}</h1>
          {sub && <p className="mt-1.5 max-w-2xl text-[15px] leading-relaxed text-muted">{sub}</p>}
        </div>
      </div>
      {right && <div className="shrink-0">{right}</div>}
    </div>
  )
}

export function Card({ title, sub, right, children, className = '' }) {
  return (
    <section className={`card p-5 sm:p-6 ${className}`}>
      {(title || right) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            {title && <h2 className="text-xl font-semibold leading-snug">{title}</h2>}
            {sub && <p className="mt-0.5 text-sm leading-relaxed text-muted">{sub}</p>}
          </div>
          {right && <div className="shrink-0">{right}</div>}
        </header>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, hint, tone = 'neutral' }) {
  const color = tone === 'bad' ? 'text-danger' : tone === 'good' ? 'text-ok' : tone === 'steel' ? 'text-steel' : 'text-ink'
  const dot = tone === 'bad' ? 'bg-danger' : tone === 'good' ? 'bg-brand' : tone === 'warn' ? 'bg-saffron' : tone === 'steel' ? 'bg-steel' : 'bg-muted/35'
  const bar = tone === 'bad' ? 'bg-danger/70' : tone === 'good' ? 'bg-brand/70' : tone === 'warn' ? 'bg-saffron/70' : tone === 'steel' ? 'bg-steel/70' : 'bg-transparent'
  return (
    <div className="card card-interactive relative overflow-hidden p-5">
      <span className={`absolute inset-x-0 top-0 h-[2.5px] ${bar}`} />
      <div className="flex items-center justify-between gap-2">
        <span className="label">{label}</span>
        <span className={`h-2 w-2 rounded-full ${dot}`} />
      </div>
      <div className={`num mt-2.5 font-serif text-[1.95rem] font-semibold leading-none tracking-tight ${color}`}>{value}</div>
      {hint && <div className="mt-2 text-xs leading-relaxed text-muted">{hint}</div>}
    </div>
  )
}

export function Chip({ children, tone = 'neutral' }) {
  const map = {
    neutral: 'surface-box text-muted',
    good: 'tone-good-box text-brand',
    steel: 'tone-steel-box text-steel',
    warn: 'tone-warn-box text-saffron',
    bad: 'tone-bad-box text-danger',
  }
  return <span className={`chip ${map[tone] || map.neutral}`}>{children}</span>
}

export function ThinkingDots({ text }) {
  return (
    <div className="inline-flex items-center gap-2.5 rounded-full border border-line bg-card px-4 py-2 text-xs font-medium text-muted shadow-xs">
      <span className="loader-ring h-2.5 w-2.5 rounded-full bg-brand" />
      <span>{text}</span>
      <span className="typing-dots flex items-center gap-1" aria-hidden="true">
        <span /><span /><span />
      </span>
    </div>
  )
}

export function Loading({ text = 'Loading', variant = 'page' }) {
  if (variant === 'inline') {
    return (
      <div className="flex items-center gap-3 py-4 text-sm font-medium text-muted">
        <span className="loader-ring h-2.5 w-2.5 rounded-full bg-brand" />
        <span>{text}</span>
        <span className="typing-dots flex items-center gap-1" aria-hidden="true">
          <span /><span /><span />
        </span>
      </div>
    )
  }

  if (variant === 'dashboard') {
    return (
      <div className="animate-fade-up space-y-6" aria-busy="true" aria-label={text}>
        <div className="space-y-2.5 border-b border-line pb-5">
          <div className="skeleton h-3 w-28" />
          <div className="skeleton h-9 w-80 max-w-full" />
          <div className="flex gap-2 pt-1">
            <div className="skeleton h-6 w-24 rounded-full" />
            <div className="skeleton h-6 w-20 rounded-full" />
            <div className="skeleton h-6 w-28 rounded-full" />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="card space-y-3 p-5">
              <div className="flex justify-between">
                <div className="skeleton h-3 w-28" />
                <div className="skeleton h-8 w-8 rounded-lg" />
              </div>
              <div className="skeleton h-8 w-36" />
              <div className="skeleton h-3 w-32" />
            </div>
          ))}
        </div>
        <div className="card space-y-4 p-6">
          <div className="skeleton h-5 w-44" />
          <div className="grid gap-4 md:grid-cols-2">
            <div className="skeleton h-32 rounded-xl" />
            <div className="skeleton h-32 rounded-xl" />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="animate-fade-up space-y-6" aria-busy="true" aria-label={text}>
      <div className="flex items-center gap-3 border-b border-line pb-5">
        <div className="skeleton h-11 w-11 rounded-xl" />
        <div className="space-y-2">
          <div className="skeleton h-7 w-52" />
          <div className="skeleton h-4 w-80 max-w-full" />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="card space-y-3 p-5">
            <div className="skeleton h-3 w-24" />
            <div className="skeleton h-8 w-28" />
            <div className="skeleton h-3 w-32" />
          </div>
        ))}
      </div>
      <div className="card space-y-3 p-6">
        <div className="skeleton h-5 w-44" />
        <div className="skeleton h-4 w-full" />
        <div className="skeleton h-4 w-5/6" />
        <div className="skeleton h-4 w-2/3" />
      </div>
    </div>
  )
}

export function ErrorBox({ error }) {
  if (!error) return null
  return (
    <div className="tone-bad-box flex items-start gap-2.5 rounded-xl p-3.5 text-sm">
      <AlertCircle size={17} className="mt-0.5 shrink-0" />
      <span>{error.message || String(error)}</span>
    </div>
  )
}

export function Empty({ children }) {
  return (
    <p className="surface-box rounded-xl border-dashed p-6 text-center text-sm text-muted">
      {children}
    </p>
  )
}

export function WhyPanel({ title = 'Show the numbers', children }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="surface-box mt-3 rounded-xl px-3.5 py-2.5 text-sm">
      <button
        type="button"
        className="flex w-full items-center justify-between font-semibold text-steel transition-colors hover:opacity-80"
        onClick={() => setOpen(!open)}
      >
        <span className="flex items-center gap-1.5"><Info size={14} />{title}</span>
        {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
      </button>
      {open && <div className="mt-2.5 border-t border-line pt-2.5">{children}</div>}
    </div>
  )
}

export function Disclaimer() {
  return (
    <p className="mt-8 border-t border-line pt-4 text-xs text-muted">
      Educational guidance computed from your own data. Not investment, tax or legal advice.
    </p>
  )
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-xs leading-snug text-muted">{hint}</span>}
    </label>
  )
}
