'use client'
import { useState } from 'react'
import { ArrowLeft, Eye, EyeOff, FileSpreadsheet, KeyRound, LockKeyhole, Moon, ShieldCheck, Sun } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useTheme } from '@/lib/theme'
import { DishaLogo } from '@/components/Logo'
import { Field } from '@/components/ui'

const PILLARS = [
  { icon: FileSpreadsheet, title: 'Built on your statements', desc: 'Reads CSV, Excel, and PDF statements you choose to upload.' },
  { icon: LockKeyhole, title: 'Zero bank logins', desc: 'Never asks for netbanking credentials or payment access.' },
  { icon: ShieldCheck, title: 'You approve every change', desc: 'Every budget update and recommendation waits for your sign-off.' },
]

export default function Login() {
  const { login, signup } = useSession()
  const { theme, toggleTheme } = useTheme()
  const [mode, setMode] = useState('login') // 'login' | 'signup' | 'forgot'
  const [resetStep, setResetStep] = useState('request') // 'request' | 'verify'
  const [f, setF] = useState({ name: '', email: '', password: '', code: '', newPassword: '' })
  const [devCode, setDevCode] = useState('')
  const [forgotMsg, setForgotMsg] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const switchMode = (next) => {
    setMode(next)
    setResetStep('request')
    setDevCode('')
    setForgotMsg('')
    setShowPw(false)
  }

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      if (mode === 'login') {
        await login(f.email, f.password)
      } else if (mode === 'signup') {
        await signup(f.name, f.email, f.password)
      } else if (resetStep === 'request') {
        const res = await api.post('/auth/forgot-password', { email: f.email })
        setForgotMsg(res.message || 'Check your email for the reset code.')
        setDevCode(res.dev_code || '')
        setResetStep('verify')
        toast.success(res.emailed ? 'Reset code sent to your email.' : 'Reset code generated.')
      } else {
        await api.post('/auth/reset-password', { email: f.email, code: f.code, new_password: f.newPassword })
        toast.success('Password updated. You can sign in now.')
        setF({ ...f, password: '', code: '', newPassword: '' })
        switchMode('login')
      }
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-5rem)] max-w-5xl items-center py-6">
      <div className="grid w-full overflow-hidden rounded-3xl border border-line bg-card shadow-[0_24px_60px_-28px_rgba(0,0,0,0.28)] lg:grid-cols-[1fr_1.18fr]">
        <div className="hero-ledger flex flex-col justify-between p-8 sm:p-10">
          <div>
            <DishaLogo size={44} variant="inverse" />

            <h1 className="mt-8 font-serif text-3xl font-semibold leading-snug text-white sm:text-[2.15rem]">
              Clear financial judgement from the statements you already have.
            </h1>
            <p className="mt-3 text-[15px] leading-relaxed text-white/80">
              Know what you can safely save, spend, and invest each month—backed by transparent calculations and zero account linking.
            </p>
          </div>

          <ul className="mt-8 space-y-4 border-t border-white/15 pt-6">
            {PILLARS.map(({ icon: Icon, title, desc }) => (
              <li key={title} className="flex items-start gap-3">
                <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white/10 text-[#d8b174]">
                  <Icon size={16} />
                </span>
                <div>
                  <div className="text-sm font-semibold text-white">{title}</div>
                  <div className="text-xs leading-relaxed text-white/75">{desc}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="flex flex-col justify-center p-7 sm:p-10">
          <div className="mb-5 flex items-center justify-between gap-3">
            {mode !== 'forgot' ? (
              <div className="surface-box flex flex-1 rounded-xl p-1">
                <button
                  type="button"
                  onClick={() => switchMode('login')}
                  className={`flex-1 rounded-lg py-2 text-sm font-semibold transition-all ${mode === 'login' ? 'bg-card text-ink shadow-xs' : 'text-muted hover:text-ink'}`}
                >
                  Sign in
                </button>
                <button
                  type="button"
                  onClick={() => switchMode('signup')}
                  className={`flex-1 rounded-lg py-2 text-sm font-semibold transition-all ${mode === 'signup' ? 'bg-card text-ink shadow-xs' : 'text-muted hover:text-ink'}`}
                >
                  Create account
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => switchMode('login')}
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline"
              >
                <ArrowLeft size={15} /> Back to sign in
              </button>
            )}
            <button
              type="button"
              onClick={toggleTheme}
              className="btn !px-2.5 !py-2"
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>

          <div className="mb-5">
            <h2 className="font-serif text-2xl font-semibold">
              {mode === 'login' ? 'Welcome back' : mode === 'signup' ? 'Set up your ledger' : 'Reset your password'}
            </h2>
            <p className="mt-1 text-sm text-muted">
              {mode === 'login'
                ? 'Sign in to review your statements, monthly plan, and CA notes.'
                : mode === 'signup'
                  ? 'Create a private workspace for your financial statements.'
                  : resetStep === 'request'
                    ? 'Enter your account email to receive a 6-digit verification code.'
                    : 'Enter the 6-digit code and choose a new password.'}
            </p>
          </div>

          <form onSubmit={submit} className="space-y-4">
            {mode === 'signup' && (
              <Field label="Your name">
                <input className="input" placeholder="e.g. Aarav Mehta" required value={f.name} onChange={set('name')} />
              </Field>
            )}

            <Field label="Email">
              <input
                className="input"
                type="email"
                placeholder="you@example.com"
                required
                value={f.email}
                onChange={set('email')}
                disabled={mode === 'forgot' && resetStep === 'verify'}
              />
            </Field>

            {mode !== 'forgot' && (
              <Field label="Password" hint={mode === 'signup' ? 'At least 8 characters' : undefined}>
                <div className="relative">
                  <input
                    className="input pr-10"
                    type={showPw ? 'text' : 'password'}
                    placeholder="••••••••"
                    required
                    minLength={mode === 'signup' ? 8 : 1}
                    value={f.password}
                    onChange={set('password')}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPw(!showPw)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted hover:text-ink"
                    aria-label={showPw ? 'Hide password' : 'Show password'}
                  >
                    {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
              </Field>
            )}

            {mode === 'forgot' && resetStep === 'verify' && (
              <>
                {forgotMsg && (
                  <div className="tone-warn-box rounded-xl p-3 text-xs leading-relaxed">
                    <div>{forgotMsg}</div>
                    {devCode && (
                      <div className="mt-1.5 flex items-center gap-2 font-semibold">
                        <KeyRound size={13} />
                        <span>Verification code: <code className="num rounded bg-card px-1.5 py-0.5 text-sm">{devCode}</code></span>
                      </div>
                    )}
                  </div>
                )}
                <Field label="6-digit reset code">
                  <input
                    className="input num tracking-widest"
                    placeholder="123456"
                    required
                    minLength={4}
                    maxLength={12}
                    value={f.code}
                    onChange={set('code')}
                  />
                </Field>
                <Field label="New password" hint="At least 8 characters">
                  <div className="relative">
                    <input
                      className="input pr-10"
                      type={showPw ? 'text' : 'password'}
                      placeholder="••••••••"
                      required
                      minLength={8}
                      value={f.newPassword}
                      onChange={set('newPassword')}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPw(!showPw)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted hover:text-ink"
                      aria-label={showPw ? 'Hide password' : 'Show password'}
                    >
                      {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </Field>
              </>
            )}

            {mode === 'login' && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => switchMode('forgot')}
                  className="text-xs font-semibold text-brand hover:underline"
                >
                  Forgot password?
                </button>
              </div>
            )}

            <button className="btn btn-primary w-full justify-center !py-2.5 text-[15px]" disabled={busy}>
              {busy
                ? 'Please wait'
                : mode === 'login'
                  ? 'Sign in'
                  : mode === 'signup'
                    ? 'Create account'
                    : resetStep === 'request'
                      ? 'Send reset code'
                      : 'Reset password'}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-muted">
            Your data stays inside your DISHA account and can be deleted completely at any time.
          </p>
        </div>
      </div>
    </div>
  )
}
