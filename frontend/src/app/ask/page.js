'use client'
import { useEffect, useRef, useState } from 'react'
import { MessageCircle, Send, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'
import { Card, PageHead, Loading, Disclaimer } from '@/components/ui'
import ResultView from '@/components/ResultView'
import PlanActions from '@/components/PlanActions'
import { MicButton, ListenButton, VoiceOptions } from '@/components/Voice'
import { speak, useVoicePrefs } from '@/lib/voice'

export default function Ask() {
  const { user } = useSession()
  const hist = useApi(`/chat/${user.id}?limit=100`)
  const [msgs, setMsgs] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const voice = useVoicePrefs()

  useEffect(() => { if (hist.data) setMsgs(hist.data.map((m) => ({ role: m.role, content: m.content, result: m.meta?.result, planId: m.meta?.plan_id, old: true }))) }, [hist.data])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])

  const send = async (q) => {
    const message = (q ?? text).trim()
    if (!message || busy) return
    setText('')
    setMsgs((m) => [...m, { role: 'user', content: message }])
    setBusy(true)
    try {
      const out = await api.post('/ask', { user_id: user.id, message })
      setMsgs((m) => [...m, { role: 'assistant', content: out.answer, result: out.result, planId: out.plan_id }])
      if (voice.auto) speak(out.answer, voice.lang)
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
      <PageHead icon={MessageCircle} title="Ask the CA" sub="Ask anything about money. The advisor reads your statements, plans and goals before it answers." right={<button className="btn" onClick={clear}><Trash2 size={14} />Clear history</button>} />
      <Card className="!p-0">
        <div className="h-[460px] space-y-3 overflow-y-auto p-4">
          {msgs.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : ''}`}>
              <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 ${m.role === 'user' ? 'bg-brand text-white' : m.error ? 'bg-danger-soft text-danger' : 'border border-line bg-white'}`}>
                {m.role === 'user' || m.error ? m.content : <ResultView result={m.result} answer={m.content} />}
                {m.role === 'assistant' && !m.error && <ListenButton text={m.content} prefs={voice} />}
                {m.role === 'assistant' && m.planId && !m.old && <PlanActions planId={m.planId} result={m.result} />}
              </div>
            </div>
          ))}
          {busy && <p className="text-sm text-muted">Reading your numbers</p>}
          <div ref={end} />
        </div>
        <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send() }}>
          <input className="input" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
          <MicButton prefs={voice} text={text} setText={setText} disabled={busy} />
          <button className="btn btn-primary" disabled={busy}><Send size={15} />Send</button>
        </form>
        <VoiceOptions prefs={voice} />
      </Card>
      <Disclaimer />
    </div>
  )
}
