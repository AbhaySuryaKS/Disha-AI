'use client'
import { useCallback, useEffect, useRef, useState } from 'react'
import { getToken } from './api'

const BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '')

export const VOICES = [
  { id: 'female', label: 'Female' },
  { id: 'male', label: 'Male' },
]
export const SPEEDS = [0.9, 1, 1.15]

const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } }
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch {} }

export function cleanForSpeech(text) {
  return String(text || '')
    .replace(/X{3,}\d{2,4}/g, 'your account')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/[*_`#>|]/g, '')
    .replace(/^\s*[-•]\s+/gm, '')
    .replace(/₹\s?([\d,]+(?:\.\d+)?)/g, '$1 rupees')
    .replace(/\bRs\.?\s*([\d,]+(?:\.\d+)?)/gi, '$1 rupees')
    .replace(/(\d+(?:\.\d+)?)\s*%/g, '$1 percent')
    .replace(/(\d+)\s*\/\s*100\b/g, '$1 out of 100')
    .replace(/\s*\n+\s*/g, '. ')
    .replace(/\.(\s*\.)+/g, '.')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

export const canListen = () => typeof window !== 'undefined' && !!(window.SpeechRecognition || window.webkitSpeechRecognition)
export const canSpeak = () => typeof window !== 'undefined'

export function useVoicePrefs() {
  const [voice, setVoice] = useState('female')
  const [auto, setAuto] = useState(false)
  const [rate, setRate] = useState(1)

  useEffect(() => {
    const saved = read('disha.voice.gender', 'female')
    setVoice(saved === 'male' ? 'male' : 'female')
    setAuto(read('disha.voice.auto', false))
    const r = read('disha.voice.rate', 1)
    setRate(SPEEDS.includes(r) ? r : 1)
  }, [])

  return {
    voice,
    auto,
    rate,
    setVoice: (v) => { const next = v === 'male' ? 'male' : 'female'; setVoice(next); write('disha.voice.gender', next) },
    setAuto: (v) => { setAuto(v); write('disha.voice.auto', v) },
    setRate: (v) => { setRate(v); write('disha.voice.rate', v) },
  }
}

const audioCache = new Map()
let activeAudio = null
let activeAbort = null
let activeSeq = 0

export function stopSpeaking() {
  activeSeq += 1
  if (activeAbort) {
    try { activeAbort.abort() } catch {}
    activeAbort = null
  }
  if (activeAudio) {
    try {
      activeAudio.pause()
      activeAudio.currentTime = 0
    } catch {}
    activeAudio = null
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
}

const FEMALE_RE = /(female|aria|jenny|sara|samantha|zira|hazel|susan|libby|sonia|natasha|neerja|heera|veena|karen|victoria|serena|clara|google uk english female)/i
const MALE_RE = /(male|david|mark|george|ryan|guy|chris|daniel|rishi|prabhat|ravi|alex|james|liam|arthur|google uk english male)/i

function fallbackBrowserSpeak(clean, voiceGender, rate, onStart, onEnd) {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    onEnd?.()
    return
  }
  const synth = window.speechSynthesis
  synth.cancel()
  const u = new SpeechSynthesisUtterance(clean)
  u.lang = 'en-IN'
  u.rate = rate || 1
  const enVoices = synth.getVoices().filter((v) => v.lang.toLowerCase().startsWith('en'))
  const preferred = enVoices.find((v) => (voiceGender === 'male' ? MALE_RE.test(v.name) : FEMALE_RE.test(v.name)))
    || enVoices.find((v) => v.lang.toLowerCase() === 'en-in')
    || enVoices[0]
  if (preferred) u.voice = preferred
  if (!preferred) u.pitch = voiceGender === 'male' ? 0.9 : 1.08
  u.onstart = () => onStart?.()
  u.onend = u.onerror = () => onEnd?.()
  onStart?.()
  synth.speak(u)
}

export async function speak(text, prefs = {}, callbacks = {}) {
  const { onLoading, onStart, onEnd } = callbacks
  const voice = prefs.voice === 'male' ? 'male' : 'female'
  const rate = prefs.rate || 1
  const clean = cleanForSpeech(text)
  if (!clean) { onEnd?.(); return }

  stopSpeaking()
  const mySeq = activeSeq
  const cacheKey = `${voice}:${clean}`

  const playUrl = (url) => {
    if (mySeq !== activeSeq) return
    const audio = new Audio(url)
    audio.playbackRate = rate
    activeAudio = audio
    audio.onended = () => {
      if (activeAudio === audio) activeAudio = null
      onEnd?.()
    }
    audio.onerror = () => {
      if (activeAudio === audio) activeAudio = null
      fallbackBrowserSpeak(clean, voice, rate, onStart, onEnd)
    }
    onStart?.()
    audio.play().catch(() => fallbackBrowserSpeak(clean, voice, rate, onStart, onEnd))
  }

  if (audioCache.has(cacheKey)) {
    playUrl(audioCache.get(cacheKey))
    return
  }

  onLoading?.()
  const ctrl = new AbortController()
  activeAbort = ctrl
  try {
    const headers = { 'Content-Type': 'application/json' }
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
    const res = await fetch(`${BASE}/tts`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ text: clean, voice }),
      signal: ctrl.signal,
    })
    if (!res.ok) throw new Error('TTS unavailable')
    const blob = await res.blob()
    if (mySeq !== activeSeq) return
    const url = URL.createObjectURL(blob)
    if (audioCache.size > 30) {
      const first = audioCache.keys().next().value
      URL.revokeObjectURL(audioCache.get(first))
      audioCache.delete(first)
    }
    audioCache.set(cacheKey, url)
    playUrl(url)
  } catch (err) {
    if (err?.name === 'AbortError' || mySeq !== activeSeq) return
    fallbackBrowserSpeak(clean, voice, rate, onStart, onEnd)
  } finally {
    if (activeAbort === ctrl) activeAbort = null
  }
}

export function useDictation(text, setText, onError) {
  const [on, setOn] = useState(false)
  const [interim, setInterim] = useState('')
  const rec = useRef(null)
  const base = useRef('')

  const stop = useCallback(() => {
    rec.current?.stop()
    setInterim('')
  }, [])

  const start = useCallback(() => {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!R) return
    const r = new R()
    r.lang = 'en-IN'
    r.interimResults = true
    r.continuous = false
    base.current = text ? `${text.trim()} ` : ''
    r.onresult = (e) => {
      const joined = Array.from(e.results).map((x) => x[0].transcript).join(' ')
      setInterim(joined)
      setText(base.current + joined)
    }
    r.onerror = (e) => {
      setOn(false)
      setInterim('')
      if (e.error !== 'aborted' && e.error !== 'no-speech') {
        onError?.(e.error === 'not-allowed' ? 'Allow the microphone for this site to speak.' : `Could not hear you (${e.error}).`)
      }
    }
    r.onend = () => {
      setOn(false)
      setInterim('')
    }
    rec.current = r
    setOn(true)
    r.start()
  }, [text, setText, onError])

  useEffect(() => () => rec.current?.abort(), [])
  return { on, interim, toggle: () => (on ? stop() : start()) }
}
