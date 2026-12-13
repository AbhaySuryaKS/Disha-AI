'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { Home, UserRound, ClipboardList, HeartPulse, MessageCircle, CalendarClock, ShieldCheck, CheckCheck, Compass, LogOut } from 'lucide-react'
import { useSession } from '@/lib/session'
import { useApi } from '@/lib/useApi'

const LINKS = [
  { href: '/', label: 'Home', icon: Home },
  { href: '/ask', label: 'Ask the CA', icon: MessageCircle },
  { href: '/wellness', label: 'Wellness', icon: HeartPulse },
  { href: '/fraud-trust', label: 'Fraud & Trust', icon: ShieldCheck },
  { href: '/life-events', label: 'Life Events', icon: CalendarClock },
  { href: '/approvals', label: 'Approvals and log', icon: CheckCheck, needs: 'approvals' },
  { href: '/acquisition', label: 'Statements', icon: ClipboardList },
  { href: '/profile', label: 'Profile', icon: UserRound },
]

export default function Navbar() {
  const path = usePathname()
  const { user, logout } = useSession()
  const vis = useApi(user ? `/visibility/${user.id}?at=${encodeURIComponent(path)}` : null)
  if (!user) return null
  const shown = LINKS.filter((l) => !l.needs || (vis.data && (vis.data.approvals + vis.data.audit) > 0))
  return (
    <aside className="side">
      <Link href="/" className="flex shrink-0 items-center gap-2.5 px-2 lg:mb-6">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand text-white"><Compass size={19} /></span>
        <span className="font-serif text-xl font-bold">DISHA <span className="text-saffron">AI</span></span>
      </Link>
      <nav className="side-nav">
        {shown.map(({ href, label, icon: Icon }) => {
          const active = href === '/' ? path === '/' : path.startsWith(href)
          return (
            <Link key={href} href={href} className={`nav-item ${active ? 'nav-active' : ''}`}>
              <Icon size={17} /><span>{label}</span>
            </Link>
          )
        })}
      </nav>
      <div className="side-foot">
        <div className="truncate px-2 text-sm font-semibold">{user.name}</div>
        <div className="truncate px-2 text-xs text-muted">{user.email}</div>
        <button className="btn mt-2 w-full justify-center" onClick={logout}><LogOut size={15} />Sign out</button>
      </div>
    </aside>
  )
}
