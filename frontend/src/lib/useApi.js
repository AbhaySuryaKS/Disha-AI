'use client'
import { useCallback, useEffect, useState } from 'react'
import { api, CHANGED } from './api'

export function useApi(path) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(Boolean(path))

  const load = useCallback(async (quiet) => {
    if (!path) return
    if (quiet !== true) setLoading(true)
    try {
      setData(await api.get(path))
      setError(null)
    } catch (e) {
      setError(e)
    } finally {
      setLoading(false)
    }
  }, [path])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    const quiet = () => document.visibilityState === 'visible' && load(true)
    window.addEventListener(CHANGED, quiet)
    window.addEventListener('focus', quiet)
    const t = setInterval(quiet, 30000)
    return () => { window.removeEventListener(CHANGED, quiet); window.removeEventListener('focus', quiet); clearInterval(t) }
  }, [load])
  return { data, error, loading, reload: () => load(), setData }
}
