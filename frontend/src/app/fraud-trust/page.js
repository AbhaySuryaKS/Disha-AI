'use client'
import { ShieldCheck } from 'lucide-react'
import { useSession } from '@/lib/session'
import { PageHead, Disclaimer } from '@/components/ui'
import AgentChat from '@/components/AgentChat'

export default function FraudTrust() {
  useSession()
  return (
    <div>
      <PageHead icon={ShieldCheck} title="Fraud & Trust" sub="Spot suspicious payments in your statements, and check any investment or money offer before you act on it." />
      <AgentChat base="trust" />
      <Disclaimer />
    </div>
  )
}
