'use client'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { Chip } from './ui'

export default function PlanActions({ planId, result, status, onChange }) {
  const [state, setState] = useState(status === 'proposed' || !status ? null : status)
  const [option, setOption] = useState(result?.recommended || 'gentle')
  const options = result?.type === 'recovery' && result?.options ? Object.keys(result.options) : null
  if (!planId || ['not_now', 'wait_or_cheaper', 'need_balance', 'no_increase', 'no_plan_needed'].includes(result?.decision)) return null
  if (state) {
    return (
      <div className="mt-3">
        <Chip tone={state === 'declined' || state === 'cancelled' ? 'neutral' : 'good'}>
          {state === 'declined' ? 'Declined' : state === 'cancelled' ? 'Cancelled' : 'Approved. Your next plan is updated.'}
        </Chip>
      </div>
    )
  }

  const act = async (kind) => {
    try {
      if (kind === 'accept') await api.post(`/plans/${planId}/accept`, options ? { option } : {})
      else await api.post(`/plans/${planId}/decline`)
      setState(kind === 'accept' ? 'accepted' : 'declined')
      onChange?.()
    } catch (e) {
      toast.error(e.message)
    }
  }

  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {options && (
        <select className="input !w-36" value={option} onChange={(e) => setOption(e.target.value)}>
          {options.map((o) => <option key={o}>{o}</option>)}
        </select>
      )}
      <button className="btn btn-primary" onClick={() => act('accept')}>Approve</button>
      <button className="btn" onClick={() => act('decline')}>Decline</button>
    </div>
  )
}
