'use client'
import { useEffect, useRef, useState } from 'react'
import { MessageCircle, Send, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Loading, Disclaimer, ThinkingDots } from '@/components/ui'
import { DishaMark } from '@/components/Logo'
import ResultView from '@/components/ResultView'
import PlanActions from '@/components/PlanActions'
import { MicButton, ListenButton, VoiceOptions } from '@/components/Voice'
import { speak, useVoicePrefs } from '@/lib/voice'

const STARTERS = [
  'How much can I safely invest every month right now?',
  'Can I afford a big purchase next month without touching my emergency fund?',
  'Where did my spending jump compared to last month?',
]

export default function Ask() {
  const { user } = useSession()
  const hist = useApi(`/chat/${user.id}?limit=100`)
  const [msgs, setMsgs] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const voice = useVoicePrefs()

  useEffect(() => {
    if (hist.data) {
      setMsgs(hist.data.map((m) => ({ role: m.role, content: m.content, result: m.meta?.result, planId: m.meta?.plan_id, old: true })))
    }
  }, [hist.data])

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth' })
  }, [msgs, busy])

  const send = async (q) => {
    const message = (q ?? text).trim()
    if (!message || busy) return
    setText('')
    setMsgs((m) => [...m, { role: 'user', content: message }])
    setBusy(true)
    try {
      const out = await api.post('/ask', { user_id: user.id, message })
      setMsgs((m) => [...m, { role: 'assistant', content: out.answer, result: out.result, planId: out.plan_id }])
      if (voice.auto) speak(out.answer, voice)
    } catch (e) {
      setMsgs((m) => [...m, { role: 'assistant', content: e.message, error: true }])
    } finally {
      setBusy(false)
    }
  }

  const clear = async () => {
    await api.del(`/chat/${user.id}`)
    setMsgs([])
    toast.success('Chat history cleared.')
  }

  if (hist.loading) return <Loading />

  return (
    <div className="space-y-4">
      <PageHead
        icon={MessageCircle}
        title="Ask the CA"
        sub="Ask anything about money. The advisor reads your statements, plans and goals before it answers."
        right={<button className="btn" onClick={clear}><Trash2 size={14} />Clear history</button>}
      />

      <Card className="overflow-hidden !p-0">
        <div className="h-[500px] space-y-4 overflow-y-auto bg-surface/70 p-4 sm:p-5">
          {msgs.length === 0 && !busy && (
            <div className="mx-auto max-w-lg py-10 text-center">
              <div className="mx-auto flex justify-center">
                <DishaMark size={46} />
              </div>
              <h2 className="mt-3 font-serif text-xl font-semibold">Ask your personal CA</h2>
              <p className="mt-1 text-sm text-muted">
                Every reply is computed against your uploaded statements, EMIs, and savings buffer.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {STARTERS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => send(s)}
                    className="rounded-full border border-line bg-card px-3.5 py-1.5 text-left text-xs font-medium text-ink shadow-2xs transition hover:border-brand/50 hover:bg-brand-soft/50"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {msgs.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-[88%] rounded-2xl px-4 py-3.5 text-[15px] leading-relaxed ${
                  m.role === 'user'
                    ? 'chat-user rounded-br-sm shadow-xs'
                    : m.error
                      ? 'tone-bad-box rounded-bl-sm'
                      : 'rounded-bl-sm border border-line bg-card shadow-xs'
                }`}
              >
                {m.role === 'user' ? (
                  <>
                    <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-white/70">You</div>
                    {m.content}
                  </>
                ) : m.error ? (
                  m.content
                ) : (
                  <>
                    <div className="mb-2 flex items-center gap-2 border-b border-line/80 pb-2">
                      <DishaMark size={20} />
                      <span className="text-xs font-bold uppercase tracking-[0.07em] text-brand">DISHA CA</span>
                    </div>
                    <ResultView result={m.result} answer={m.content} />
                    <ListenButton text={m.content} prefs={voice} />
                    {m.planId && !m.old && <PlanActions planId={m.planId} result={m.result} />}
                  </>
                )}
              </div>
            </div>
          ))}

          {busy && <ThinkingDots text="Reading your numbers" />}
          <div ref={end} />
        </div>

        <form className="flex items-center gap-2 border-t border-line bg-card p-3.5" onSubmit={(e) => { e.preventDefault(); send() }}>
          <input
            className="input flex-1"
            maxLength={2000}
            placeholder="Ask about savings, EMIs, affordability, or a financial goal…"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <MicButton text={text} setText={setText} disabled={busy} />
          <button className="btn btn-primary shrink-0" disabled={busy || !text.trim()}>
            <Send size={15} />Send
          </button>
        </form>
        <VoiceOptions prefs={voice} />
      </Card>
      <Disclaimer />
    </div>
  )
}
