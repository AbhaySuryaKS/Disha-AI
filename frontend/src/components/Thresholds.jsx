'use client'
import { useApi } from '@/lib/useApi'
import { WhyPanel } from '@/components/ui'

export default function Thresholds() {
  const th = useApi('/config/thresholds')
  if (!th.data) return null
  return (
    <WhyPanel title="Why these numbers? The rules DISHA uses">
      <p className="mb-3 text-muted">These are common rules of thumb, not personal professional advice. Every figure on this page comes from them and your own statements.</p>
      <table className="t w-full text-sm">
        <tbody>
          {th.data.map((x) => (
            <tr key={x.key}>
              <td className="w-48 align-top font-semibold">{x.label}</td>
              <td className="align-top">
                <span className="font-medium text-ink">{x.value}</span>
                <div className="mt-0.5 text-xs text-muted">{x.why}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </WhyPanel>
  )
}
