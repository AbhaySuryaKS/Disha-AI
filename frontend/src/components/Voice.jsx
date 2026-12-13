'use client'
import { useEffect, useState } from 'react'
import { Mic, MicOff, Volume2, VolumeX } from 'lucide-react'
import { toast } from 'sonner'
import { LANGS, canListen, canSpeak, speak, stopSpeaking, useDictation } from '@/lib/voice'

export function MicButton({ prefs, text, setText, disabled }) {
  const [ok, setOk] = useState(false)
  useEffect(() => setOk(canListen()), [])
  const d = useDictation(prefs.lang, text, setText, (m) => toast.error(m))
  if (!ok) return null
  return (
    <button type="button" className={`btn self-end ${d.on ? 'btn-primary' : ''}`} disabled={disabled} onClick={d.toggle} aria-label={d.on ? 'Stop listening' : 'Speak your question'} title={d.on ? 'Stop listening' : 'Speak your question'}>
      {d.on ? <MicOff size={16} /> : <Mic size={16} />}
    </button>
  )
}

export function ListenButton({ text, prefs }) {
  const [ok, setOk] = useState(false)
  const [on, setOn] = useState(false)
  useEffect(() => setOk(canSpeak()), [])
  useEffect(() => () => stopSpeaking(), [])
  if (!ok || !text) return null
  const go = () => {
    if (on) { stopSpeaking(); setOn(false); return }
    setOn(true)
    if (!speak(text, prefs.lang, () => setOn(false)) && prefs.lang !== 'en-IN') toast.message('This device has no voice for that language, so it may sound off.')
  }
  return (
    <button type="button" className="mt-1 inline-flex items-center gap-1 text-xs text-muted hover:text-ink" onClick={go} aria-label={on ? 'Stop reading' : 'Read this aloud'}>
      {on ? <VolumeX size={14} /> : <Volume2 size={14} />}{on ? 'Stop' : 'Listen'}
    </button>
  )
}

export function VoiceOptions({ prefs }) {
  const [ok, setOk] = useState(false)
  useEffect(() => setOk(canListen() || canSpeak()), [])
  if (!ok) return null
  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-line px-3 py-2 text-xs text-muted">
      <label className="flex items-center gap-1">Voice language
        <select className="input !w-auto !py-0.5 text-xs" value={prefs.lang} onChange={(e) => prefs.setLang(e.target.value)}>{LANGS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select>
      </label>
      {canSpeak() && <label className="flex items-center gap-1"><input type="checkbox" checked={prefs.auto} onChange={(e) => { prefs.setAuto(e.target.checked); if (!e.target.checked) stopSpeaking() }} />Read answers aloud</label>}
      {canListen() && <span>Your voice is turned into text by your browser's speech service (Chrome sends it to Google). Check the text before you send.</span>}
    </div>
  )
}
