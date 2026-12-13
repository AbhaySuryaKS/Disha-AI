'use client'
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, getToken, setToken } from './api'

const Ctx = createContext(null)
export const useSession = () => useContext(Ctx)

export function SessionProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)

  const refresh = useCallback(async () => {
    if (!getToken()) { setUser(null); setReady(true); return null }
    try {
      const me = await api.get('/auth/me')
      setUser(me)
      return me
    } catch {
      setToken(null)
      setUser(null)
      return null
    } finally {
      setReady(true)
    }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  const value = useMemo(() => ({
    user, ready, refresh,
    async login(email, password) {
      const r = await api.post('/auth/login', { email, password })
      setToken(r.token)
      return refresh()
    },
    async signup(name, email, password) {
      const r = await api.post('/auth/signup', { name, email, password })
      setToken(r.token)
      return refresh()
    },
    logout() {
      setToken(null)
      setUser(null)
      window.location.href = '/login'
    },
  }), [user, ready, refresh])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
