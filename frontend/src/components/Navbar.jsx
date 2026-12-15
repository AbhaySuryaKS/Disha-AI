'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { Home, UserRound, ClipboardList, HeartPulse, MessageCircle, CalendarClock, ShieldCheck, CheckCheck, LogOut, Moon, Sun } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useTheme } from '@/lib/theme'
import { useApi } from '@/lib/useApi'
import { DishaLogo } from '@/components/Logo'

const LINKS = [
  { href: '/', label: 'Home', icon: Home },
  { href: '/ask', label: 'Ask the CA', icon: MessageCircle },
  { href: '/wellness', label: 'Wellness', icon: HeartPulse },
  { href: '/fraud-trust', label: 'Fraud & Trust', icon: ShieldCheck },
  { href: '/life-events', label: 'Life Events', icon: CalendarClock },
  { href: '/approvals', label: 'Approvals & Log', icon: CheckCheck, needs: 'approvals' },
  { href: '/acquisition', label: 'Statements', icon: ClipboardList },
  { href: '/profile', label: 'Profile', icon: UserRound },
]

export default function Navbar() {
  const path = usePathname()
  const { user, logout } = useSession()
  const { theme, toggleTheme } = useTheme()
  const vis = useApi(user ? `/visibility/${user.id}?at=${encodeURIComponent(path)}` : null)
  if (!user) return null
  const shown = LINKS.filter((l) => !l.needs || (vis.data && (vis.data.approvals + vis.data.audit) > 0))
  const initials = (user.name || user.email || 'U')
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join('')

  return (
    <aside className="side">
      <div className="flex shrink-0 items-center justify-between gap-2 px-1 lg:mb-6">
        <Link href="/">
          <DishaLogo size={36} />
        </Link>
        <button
          type="button"
          onClick={toggleTheme}
          className="hidden h-8 w-8 place-items-center rounded-lg border border-line bg-surface text-muted transition hover:text-ink lg:grid"
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
        </button>
      </div>

      <nav className="side-nav" aria-label="Primary navigation">
        {shown.map(({ href, label, icon: Icon }) => {
          const active = href === '/' ? path === '/' : path.startsWith(href)
          return (
            <Link key={href} href={href} className={`nav-item ${active ? 'nav-active' : ''}`}>
              <Icon size={17} strokeWidth={active ? 2.1 : 1.85} />
              <span>{label}</span>
            </Link>
          )
        })}
      </nav>

      <div className="flex shrink-0 items-center gap-1.5 lg:hidden">
        <button
          type="button"
          onClick={toggleTheme}
          className="btn !px-2.5 !py-1.5"
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
        </button>
        <button
          type="button"
          onClick={logout}
          className="btn !px-2.5 !py-1.5"
          title="Sign out"
          aria-label="Sign out"
        >
          <LogOut size={15} />
        </button>
      </div>

      <div className="side-foot">
        <Link href="/profile" className="surface-box flex items-center gap-2.5 rounded-xl p-2.5 transition hover:border-brand/40">
          <span className="tone-good-box grid h-9 w-9 shrink-0 place-items-center rounded-lg text-xs font-bold text-brand">
            {initials}
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold leading-tight text-ink">{user.name}</div>
            <div className="truncate text-xs text-muted">{user.email}</div>
          </div>
        </Link>
        <button className="btn mt-2.5 w-full justify-center" onClick={logout}>
          <LogOut size={15} />Sign out
        </button>
      </div>
    </aside>
  )
}
