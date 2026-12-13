'use client'
import { useCallback, useEffect, useRef, useState } from 'react'

export const LANGS = [['en-IN', 'English'], ['hi-IN', 'हिन्दी'], ['kn-IN', 'ಕನ್ನಡ']]

const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } }
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch {} }

export function cleanForSpeech(text) {
  return String(text || '')
    .replace(/X{3,}\d{2,4}/g, 'an account')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/[*_`#>|]/g, '')
    .replace(/^\s*[-•]\s+/gm, '')
    .replace(/₹\s?([\d,]+(?:\.\d+)?)/g, '$1 rupees')
    .replace(/\s*\n+\s*/g, '. ')
    .replace(/\.(\s*\.)+/g, '.')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

export const canListen = () => typeof window !== 'undefined' && !!(window.SpeechRecognition || window.webkitSpeechRecognition)
export const canSpeak = () => typeof window !== 'undefined' && 'speechSynthesis' in window

export function useVoicePrefs() {
  const [lang, setLang] = useState('en-IN')
  const [auto, setAuto] = useState(false)
  useEffect(() => { setLang(read('disha.voice.lang', 'en-IN')); setAuto(read('disha.voice.auto', false)) }, [])
  return {
    lang, auto,
    setLang: (v) => { setLang(v); write('disha.voice.lang', v) },
    setAuto: (v) => { setAuto(v); write('disha.voice.auto', v) },
  }
}

export function speak(text, lang, onEnd) {
  if (!canSpeak()) return false
  const synth = window.speechSynthesis
  synth.cancel()
  const clean = cleanForSpeech(text)
  if (!clean) return false
  const u = new SpeechSynthesisUtterance(clean)
  u.lang = lang
  const voice = synth.getVoices().find((v) => v.lang === lang) || synth.getVoices().find((v) => v.lang.startsWith(lang.slice(0, 2)))
  if (voice) u.voice = voice
  u.onend = u.onerror = () => onEnd?.()
  synth.speak(u)
  return !!voice
}

export const stopSpeaking = () => { if (canSpeak()) window.speechSynthesis.cancel() }

export function useDictation(lang, text, setText, onError) {
  const [on, setOn] = useState(false)
  const rec = useRef(null)
  const base = useRef('')

  const stop = useCallback(() => { rec.current?.stop() }, [])
  const start = useCallback(() => {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!R) return
    const r = new R()
    r.lang = lang
    r.interimResults = true
    r.continuous = false
    base.current = text ? `${text.trim()} ` : ''
    r.onresult = (e) => setText(base.current + Array.from(e.results).map((x) => x[0].transcript).join(' '))
    r.onerror = (e) => { setOn(false); if (e.error !== 'aborted' && e.error !== 'no-speech') onError?.(e.error === 'not-allowed' ? 'Allow the microphone for this site to speak.' : `Could not hear you (${e.error}).`) }
    r.onend = () => setOn(false)
    rec.current = r
    setOn(true)
    r.start()
  }, [lang, text, setText, onError])

  useEffect(() => () => rec.current?.abort(), [])
  return { on, toggle: () => (on ? stop() : start()) }
}
