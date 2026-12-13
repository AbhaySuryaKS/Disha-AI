'use client'
import { CalendarClock } from 'lucide-react'
import { useSession } from '@/lib/session'
import { PageHead, Disclaimer } from '@/components/ui'
import AgentChat from '@/components/AgentChat'

export default function LifeEvents() {
  useSession()
  return (
    <div>
      <PageHead icon={CalendarClock} title="Life Events" sub="Tell DISHA what is coming up or what already happened. It plans around your real savings and, once you approve, updates your budget." />
      <AgentChat base="life" />
      <Disclaimer />
    </div>
  )
}
