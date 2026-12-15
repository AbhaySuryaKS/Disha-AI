'use client'
import { createContext, useContext, useEffect, useMemo, useState } from 'react'

const ThemeCtx = createContext({ theme: 'light', toggleTheme: () => {}, setTheme: () => {} })
export const useTheme = () => useContext(ThemeCtx)

const KEY = 'disha-theme'

function apply(next) {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.classList.toggle('dark', next === 'dark')
  root.dataset.theme = next
  root.style.colorScheme = next
}

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState('light')

  useEffect(() => {
    let initial = 'light'
    try {
      const saved = localStorage.getItem(KEY)
      if (saved === 'dark' || saved === 'light') initial = saved
      else if (window.matchMedia?.('(prefers-color-scheme: dark)').matches) initial = 'dark'
    } catch {}
    setThemeState(initial)
    apply(initial)
  }, [])

  const setTheme = (next) => {
    setThemeState(next)
    apply(next)
    try { localStorage.setItem(KEY, next) } catch {}
  }

  const value = useMemo(
    () => ({ theme, setTheme, toggleTheme: () => setTheme(theme === 'dark' ? 'light' : 'dark') }),
    [theme],
  )

  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>
}
