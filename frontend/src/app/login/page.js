'use client'
import { useState } from 'react'
import { Compass } from 'lucide-react'
import { toast } from 'sonner'
import { useSession } from '@/lib/session'
import { Field } from '@/components/ui'

export default function Login() {
  const { login, signup } = useSession()
  const [mode, setMode] = useState('login')
  const [f, setF] = useState({ name: '', email: '', password: '' })
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      if (mode === 'login') await login(f.email, f.password)
      else await signup(f.name, f.email, f.password)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-md py-10">
      <div className="mb-6 text-center">
        <span className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-brand text-white"><Compass size={26} /></span>
        <h1 className="mt-3 text-4xl font-semibold">DISHA <span className="text-saffron">AI</span></h1>
        <p className="mt-1 text-muted">A personal CA that works from the bank statements you upload. No bank login, no payment access.</p>
      </div>
      <form onSubmit={submit} className="card space-y-4 p-6">
        {mode === 'signup' && <Field label="Your name"><input className="input" required value={f.name} onChange={set('name')} /></Field>}
        <Field label="Email"><input className="input" type="email" required value={f.email} onChange={set('email')} /></Field>
        <Field label="Password" hint={mode === 'signup' ? 'At least 8 characters' : undefined}>
          <input className="input" type="password" required minLength={mode === 'signup' ? 8 : 1} value={f.password} onChange={set('password')} />
        </Field>
        <button className="btn btn-primary w-full justify-center" disabled={busy}>{busy ? 'Please wait' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
        <button type="button" className="w-full text-center text-sm font-semibold text-brand underline" onClick={() => setMode(mode === 'login' ? 'signup' : 'login')}>
          {mode === 'login' ? 'New here? Create an account' : 'Have an account? Sign in'}
        </button>
      </form>
    </div>
  )
}
