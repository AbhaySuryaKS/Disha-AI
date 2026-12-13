'use client'
import { useEffect, useRef, useState } from 'react'
import { Send, Loader2, ExternalLink, ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { Chip } from '@/components/ui'
import Prose from '@/components/Prose'
import PlanActions from '@/components/PlanActions'
import { rupee, label, humanize } from '@/lib/format'
import { MicButton, ListenButton, VoiceOptions } from '@/components/Voice'
import { speak, useVoicePrefs } from '@/lib/voice'

const VERDICT = {
  blocked: ['bad', 'Do not proceed', ShieldAlert], not_verified: ['bad', 'Could not be verified', ShieldAlert],
  not_now: ['warn', 'Not now', ShieldQuestion], reduce: ['warn', 'Smaller amount only', ShieldQuestion], can_consider: ['good', 'Passes the checks', ShieldCheck],
}

function Sources({ list }) {
  if (!list?.length) return null
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {list.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="inline-flex max-w-[16rem] items-center gap-1 truncate rounded-full border border-line bg-white px-2.5 py-1 text-xs text-brand hover:underline"><ExternalLink size={11} />{s.title || new URL(s.url).hostname}</a>)}
    </div>
  )
}

function Card_({ c, onChange }) {
  if (c.type === 'verdict') {
    const [tone, text, Icon] = VERDICT[c.verdict] || ['neutral', humanize(c.verdict), ShieldQuestion]
    return (
      <div className={`mt-2 flex items-center gap-2 rounded-xl border p-3 text-sm ${tone === 'bad' ? 'border-danger bg-[#fdeeee]' : tone === 'warn' ? 'border-saffron bg-saffron-soft' : 'border-brand bg-brand-soft'}`}>
        <Icon size={18} /><b>{c.organisation}: {text}</b>{c.max_safe_amount > 0 && c.verdict !== 'blocked' && c.verdict !== 'not_verified' && <span className="ml-auto text-muted">Safe up to {rupee(c.max_safe_amount)}</span>}
      </div>
    )
  }
  if (c.type === 'research' || c.type === 'alternatives') return <Sources list={c.sources} />
  if (c.type === 'life_plan') {
    const n = c.numbers
    return (
      <div className="mt-2 rounded-xl border border-saffron bg-saffron-soft p-3 text-sm">
        <div className="mb-2 flex flex-wrap items-center gap-2"><b>{c.title}</b><Chip tone={c.decision === 'plan' ? 'good' : c.decision === 'stretch' ? 'warn' : 'bad'}>{c.decision === 'plan' ? 'Doable' : c.decision === 'stretch' ? 'Doable with your cash cushion' : 'Not doable as asked'}</Chip></div>
        <div className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          <div className="flex justify-between"><span className="text-muted">To cover</span><b className="num">{rupee(n.amount_to_cover)}</b></div>
          <div className="flex justify-between"><span className="text-muted">Over</span><b className="num">{n.months} months</b></div>
          <div className="flex justify-between"><span className="text-muted">Set aside monthly</span><b className="num">{rupee(n.monthly_needed)}</b></div>
          <div className="flex justify-between"><span className="text-muted">Savings you can carry</span><b className="num">{rupee(n.monthly_saving_capacity)}</b></div>
          {n.flex_cut_pct > 0 && <div className="flex justify-between"><span className="text-muted">Trim flexible spending by</span><b className="num">{Math.round(n.flex_cut_pct * 100)}%</b></div>}
          <div className="flex justify-between"><span className="text-muted">New savings target</span><b className="num">{rupee(c.savings_target)}</b></div>
        </div>
        {c.limits && Object.keys(c.limits).length > 0 && <p className="mt-2 text-muted">New limits: {Object.entries(c.limits).map(([k, v]) => `${label(k)} ${rupee(v)}`).join(', ')}</p>}
        <PlanActions planId={c.plan_id} status={c.plan_status} result={{ decision: c.decision === 'not_feasible' ? 'not_now' : 'plan' }} onChange={onChange} />
      </div>
    )
  }
  return null
}

export default function AgentChat({ base, onChange }) {
  const { user } = useSession()
  const [msgs, setMsgs] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const voice = useVoicePrefs()

  useEffect(() => {
    let live = true
    ;(async () => {
      try {
        let t = await api.get(`/${base}/thread/${user.id}`)
        if (!t.length) { await api.post(`/${base}/open`, { user_id: user.id, message: '' }); t = await api.get(`/${base}/thread/${user.id}`) }
        if (live) setMsgs(t)
      } catch (e) { if (live) { setMsgs([]); toast.error(e.message) } }
    })()
    return () => { live = false }
  }, [base, user.id])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs, busy])

  const send = async () => {
    const m = text.trim()
    if (!m || busy) return
    setText(''); setBusy(true)
    setMsgs((x) => [...x, { role: 'user', content: m }])
    try {
      const r = await api.post(`/${base}/chat`, { user_id: user.id, message: m })
      setMsgs((x) => [...x, { role: 'assistant', content: r.answer, meta: { cards: r.cards } }])
      if (voice.auto) speak(r.answer, voice.lang)
      onChange?.()
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }

  return (
    <div className="card flex h-[calc(100vh-13rem)] min-h-[26rem] flex-col p-0">
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {msgs === null && <div className="flex items-center gap-2 text-muted"><Loader2 className="animate-spin" size={16} />Getting ready</div>}
        {(msgs || []).map((m, i) => m.role === 'user' ? (
          <div key={i} className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-brand px-4 py-2.5 text-white">{m.content}</div>
        ) : (
          <div key={i} className="max-w-[92%]">
            <div className="rounded-2xl rounded-bl-sm border border-line bg-white px-4 py-3"><Prose text={m.content} /><ListenButton text={m.content} prefs={voice} /></div>
            {(m.meta?.cards || []).map((c, j) => <Card_ key={j} c={c} onChange={onChange} />)}
          </div>
        ))}
        {busy && <div className="flex items-center gap-2 text-sm text-muted"><Loader2 className="animate-spin" size={15} />Working on it, this can take a few seconds when it searches the web</div>}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send() }}>
        <textarea className="input flex-1 resize-none" rows={2} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
        <MicButton prefs={voice} text={text} setText={setText} disabled={busy} />
        <button className="btn btn-primary self-end" disabled={busy || !text.trim()}><Send size={16} />Send</button>
      </form>
      <VoiceOptions prefs={voice} />
    </div>
  )
}
