'use client'
import { useEffect, useState } from 'react'
import { Mic, MicOff, Volume2, VolumeX, AudioLines, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { VOICES, SPEEDS, canListen, canSpeak, speak, stopSpeaking, useDictation } from '@/lib/voice'

export function MicButton({ text, setText, disabled }) {
  const [ok, setOk] = useState(false)
  useEffect(() => setOk(canListen()), [])
  const d = useDictation(text, setText, (m) => toast.error(m))
  if (!ok) return null
  return (
    <button
      type="button"
      className={`btn self-end ${d.on ? 'btn-primary' : ''}`}
      disabled={disabled}
      onClick={d.toggle}
      aria-label={d.on ? 'Stop listening' : 'Speak your question'}
      title={d.on ? 'Stop listening' : 'Speak your question'}
    >
      {d.on ? (
        <>
          <span className="voice-wave flex items-center gap-0.5 text-white" aria-hidden="true">
            <span /><span /><span /><span />
          </span>
          <span className="hidden text-xs sm:inline">Listening</span>
          <MicOff size={15} />
        </>
      ) : (
        <Mic size={16} />
      )}
    </button>
  )
}

export function ListenButton({ text, prefs }) {
  const [ok, setOk] = useState(false)
  const [status, setStatus] = useState('idle') // 'idle' | 'loading' | 'playing'
  useEffect(() => setOk(canSpeak()), [])
  useEffect(() => () => stopSpeaking(), [])
  if (!ok || !text) return null

  const go = () => {
    if (status !== 'idle') {
      stopSpeaking()
      setStatus('idle')
      return
    }
    speak(text, prefs, {
      onLoading: () => setStatus('loading'),
      onStart: () => setStatus('playing'),
      onEnd: () => setStatus('idle'),
    })
  }

  return (
    <button
      type="button"
      className={`mt-2.5 inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition ${
        status !== 'idle'
          ? 'tone-good-box text-brand'
          : 'surface-box text-muted hover:text-ink'
      }`}
      onClick={go}
      aria-label={status !== 'idle' ? 'Stop reading' : 'Read this aloud'}
    >
      {status === 'loading' ? (
        <>
          <Loader2 size={13} className="animate-spin text-brand" />
          <span>Preparing voice…</span>
        </>
      ) : status === 'playing' ? (
        <>
          <span className="voice-wave flex items-center gap-0.5 text-brand" aria-hidden="true">
            <span /><span /><span />
          </span>
          <span>Stop</span>
          <VolumeX size={13} />
        </>
      ) : (
        <>
          <Volume2 size={13} />
          <span>Listen</span>
        </>
      )}
    </button>
  )
}

export function VoiceOptions({ prefs }) {
  const [speakOk, setSpeakOk] = useState(false)
  const [listenOk, setListenOk] = useState(false)
  useEffect(() => {
    setSpeakOk(canSpeak())
    setListenOk(canListen())
  }, [])
  if (!speakOk && !listenOk) return null
  return (
    <div className="surface-box flex flex-wrap items-center gap-x-4 gap-y-2 border-x-0 border-b-0 px-4 py-2.5 text-xs text-muted">
      <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
        <AudioLines size={14} className="text-brand" /> Voice assistant
      </span>

      <div className="flex items-center gap-1.5">
        <span>Voice</span>
        <div className="inline-flex rounded-lg border border-line bg-card p-0.5">
          {VOICES.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => prefs.setVoice(v.id)}
              className={`rounded-md px-2.5 py-0.5 text-[11px] font-semibold transition ${
                prefs.voice === v.id ? 'bg-brand text-white' : 'text-muted hover:text-ink'
              }`}
            >
              {v.label}
            </button>
          ))}
        </div>
      </div>

      {speakOk && (
        <div className="flex items-center gap-1.5">
          <span>Speed</span>
          <div className="inline-flex rounded-lg border border-line bg-card p-0.5">
            {SPEEDS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => prefs.setRate(s)}
                className={`rounded-md px-2 py-0.5 text-[11px] font-semibold transition ${
                  prefs.rate === s ? 'bg-brand text-white' : 'text-muted hover:text-ink'
                }`}
              >
                {s}x
              </button>
            ))}
          </div>
        </div>
      )}

      {speakOk && (
        <label className="flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={prefs.auto}
            onChange={(e) => {
              prefs.setAuto(e.target.checked)
              if (!e.target.checked) stopSpeaking()
            }}
          />
          <span>Read replies aloud</span>
        </label>
      )}
    </div>
  )
}
