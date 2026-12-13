'use client'
import { useEffect } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { useSession } from '@/lib/session'
import { Loading } from './ui'

export default function AuthGate({ children }) {
  const { user, ready } = useSession()
  const path = usePathname()
  const router = useRouter()
  const isLogin = path === '/login'

  useEffect(() => {
    if (!ready) return
    if (!user && !isLogin) router.replace('/login')
    if (user && isLogin) router.replace('/')
  }, [ready, user, isLogin, router])

  if (!ready) return <Loading />
  if (!user && !isLogin) return <Loading text="Redirecting to sign in" />
  return children
}
