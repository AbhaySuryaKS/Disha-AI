'use client'
import { useApi } from '@/lib/useApi'
import { WhyPanel } from '@/components/ui'

export default function Thresholds() {
  const th = useApi('/config/thresholds')
  if (!th.data) return null
  return (
    <WhyPanel title="Why these numbers? The rules DISHA uses">
      <p className="mb-2 text-muted">These are common rules of thumb, not personal professional advice. Every figure on this page comes from them and your own statements.</p>
      <table className="t w-full text-sm"><tbody>
        {th.data.map((x) => (
          <tr key={x.key}><td className="w-44 font-semibold align-top">{x.label}</td><td className="align-top">{x.value}<div className="text-xs text-muted">{x.why}</div></td></tr>
        ))}
      </tbody></table>
    </WhyPanel>
  )
}
