'use client'
import { useEffect, useRef, useState } from 'react'
import { Send, ExternalLink, ShieldAlert, ShieldCheck, ShieldQuestion, CalendarClock } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { Chip, Loading, ThinkingDots } from '@/components/ui'
import { DishaMark } from '@/components/Logo'
import Prose from '@/components/Prose'
import PlanActions from '@/components/PlanActions'
import { rupee, label, humanize } from '@/lib/format'
import { MicButton, ListenButton, VoiceOptions } from '@/components/Voice'
import { speak, useVoicePrefs } from '@/lib/voice'

const VERDICT = {
  blocked: ['bad', 'Do not proceed', ShieldAlert],
  not_verified: ['bad', 'Could not be verified', ShieldAlert],
  not_now: ['warn', 'Not now', ShieldQuestion],
  reduce: ['warn', 'Smaller amount only', ShieldQuestion],
  can_consider: ['good', 'Passes the checks', ShieldCheck],
}

function Sources({ list }) {
  if (!list?.length) return null
  return (
    <div className="mt-2.5 flex flex-wrap gap-2">
      {list.map((s) => (
        <a
          key={s.url}
          href={s.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex max-w-[16rem] items-center gap-1.5 truncate rounded-full border border-line bg-card px-3 py-1 text-xs font-medium text-brand hover:border-brand/40 hover:underline"
        >
          <ExternalLink size={11} />{s.title || new URL(s.url).hostname}
        </a>
      ))}
    </div>
  )
}

function Card_({ c, onChange }) {
  if (c.type === 'verdict') {
    const [tone, text, Icon] = VERDICT[c.verdict] || ['neutral', humanize(c.verdict), ShieldQuestion]
    const box = tone === 'bad' ? 'tone-bad-box' : tone === 'warn' ? 'tone-warn-box' : 'tone-good-box'
    return (
      <div className={`mt-2.5 flex flex-wrap items-center gap-2.5 rounded-2xl p-3.5 text-sm shadow-xs ${box}`}>
        <Icon size={18} />
        <b className="font-semibold">{c.organisation}: {text}</b>
        {c.max_safe_amount > 0 && c.verdict !== 'blocked' && c.verdict !== 'not_verified' && (
          <span className="num ml-auto font-semibold opacity-90">Safe up to {rupee(c.max_safe_amount)}</span>
        )}
      </div>
    )
  }
  if (c.type === 'research' || c.type === 'alternatives') return <Sources list={c.sources} />
  if (c.type === 'life_plan') {
    const n = c.numbers
    return (
      <div className="tone-warn-box mt-2.5 rounded-2xl p-4 text-sm shadow-xs">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <CalendarClock size={16} className="text-saffron" />
          <b className="font-serif text-base text-ink">{c.title}</b>
          <Chip tone={c.decision === 'plan' ? 'good' : c.decision === 'stretch' ? 'warn' : 'bad'}>
            {c.decision === 'plan' ? 'Doable' : c.decision === 'stretch' ? 'Doable with your cash cushion' : 'Not doable as asked'}
          </Chip>
        </div>
        <div className="grid gap-2.5 rounded-xl border border-line bg-card p-3 sm:grid-cols-2">
          <div className="flex justify-between gap-2"><span className="text-muted">To cover</span><b className="num text-ink">{rupee(n.amount_to_cover)}</b></div>
          <div className="flex justify-between gap-2"><span className="text-muted">Timeline</span><b className="num text-ink">{n.months} months</b></div>
          <div className="flex justify-between gap-2"><span className="text-muted">Set aside monthly</span><b className="num text-ink">{rupee(n.monthly_needed)}</b></div>
          <div className="flex justify-between gap-2"><span className="text-muted">Savings capacity</span><b className="num text-ink">{rupee(n.monthly_saving_capacity)}</b></div>
          {n.flex_cut_pct > 0 && <div className="flex justify-between gap-2"><span className="text-muted">Trim flexible spend</span><b className="num text-ink">{Math.round(n.flex_cut_pct * 100)}%</b></div>}
          <div className="flex justify-between gap-2"><span className="text-muted">New savings target</span><b className="num text-ink">{rupee(c.savings_target)}</b></div>
        </div>
        {c.limits && Object.keys(c.limits).length > 0 && (
          <p className="mt-2.5 text-xs text-muted">
            New limits: {Object.entries(c.limits).map(([k, v]) => `${label(k)} ${rupee(v)}`).join(', ')}
          </p>
        )}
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
      if (voice.auto) speak(r.answer, voice)
      onChange?.()
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }

  const agentLabel = base === 'trust' ? 'Fraud & Trust Agent' : 'Life Events Planner'
  const placeholder =
    base === 'trust'
      ? 'Paste an investment pitch, scheme name, or suspicious transaction to verify…'
      : 'Describe an upcoming event, expense, or change in income…'

  return (
    <div className="card flex h-[calc(100vh-14rem)] min-h-[28rem] flex-col overflow-hidden p-0">
      <div className="flex-1 space-y-4 overflow-y-auto bg-surface/70 p-4 sm:p-5">
        {msgs === null && <Loading variant="inline" text="Getting ready" />}
        {(msgs || []).map((m, i) => m.role === 'user' ? (
          <div key={i} className="flex justify-end">
            <div className="chat-user max-w-[85%] rounded-2xl rounded-br-sm px-4 py-3 text-[15px] shadow-xs">
              <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-white/70">You</div>
              {m.content}
            </div>
          </div>
        ) : (
          <div key={i} className="max-w-[92%]">
            <div className="rounded-2xl rounded-bl-sm border border-line bg-card px-4 py-3.5 text-[15px] leading-relaxed shadow-xs">
              <div className="mb-2 flex items-center gap-2 border-b border-line/80 pb-2">
                <DishaMark size={20} />
                <span className="text-xs font-bold uppercase tracking-[0.07em] text-brand">{agentLabel}</span>
              </div>
              <Prose text={m.content} />
              <ListenButton text={m.content} prefs={voice} />
            </div>
            {(m.meta?.cards || []).map((c, j) => <Card_ key={j} c={c} onChange={onChange} />)}
          </div>
        ))}
        {busy && <ThinkingDots text="Working on it, checking your data" />}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line bg-card p-3.5" onSubmit={(e) => { e.preventDefault(); send() }}>
        <textarea
          className="input flex-1 resize-none"
          rows={2}
          placeholder={placeholder}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
        />
        <MicButton text={text} setText={setText} disabled={busy} />
        <button className="btn btn-primary self-end" disabled={busy || !text.trim()}>
          <Send size={16} />Send
        </button>
      </form>
      <VoiceOptions prefs={voice} />
    </div>
  )
}
