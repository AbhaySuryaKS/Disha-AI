'use client'
import { Chip, WhyPanel } from './ui'
import Details from './Details'
import Prose from './Prose'

const TONE = { likely_scam: 'bad', high_risk: 'bad', caution: 'warn', no_red_flags_found: 'good' }
const TEXT = { likely_scam: 'Likely a scam', high_risk: 'High risk', caution: 'Caution', no_red_flags_found: 'No red flags found' }

export function TrustView({ r, hideSummary }) {
  return (
    <div className="space-y-3">
      {r.summary && !hideSummary && <Prose text={r.summary} />}
      <div className="flex flex-wrap items-center gap-2">
        <Chip tone={TONE[r.verdict] || 'neutral'}>{TEXT[r.verdict] || r.verdict}</Chip>
        <span className="text-sm text-muted">Risk score {r.risk_score}/100. This is a red-flag check, never a promise that something is safe.</span>
      </div>
      {r.flags?.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {r.flags.map((f) => <li key={f.id}>{f.text}</li>)}
        </ul>
      )}
      {r.returns?.length > 0 && (
        <p className="text-sm">Promised: {r.returns.map((x) => `${x.text} (about ${Math.round(x.annual_pct)}% a year)`).join(', ')}</p>
      )}
      {r.crypto_note && <p className="rounded-lg bg-saffron-soft p-2 text-sm">{r.crypto_note}</p>}
      {r.how_to_verify?.length > 0 && (
        <div className="text-sm">
          <div className="label">How to verify</div>
          <ul className="list-disc pl-5">{r.how_to_verify.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </div>
      )}
      {r.alternatives?.length > 0 && (
        <div className="text-sm">
          <div className="label">Regulated alternatives</div>
          <ul className="mt-1 space-y-1">
            {r.alternatives.map((a) => (
              <li key={a.name} className="rounded-lg border border-line bg-white p-2">
                <b>{a.name}</b> <span className="text-muted">({a.regulator})</span>
                <div className="text-muted">{a.note}</div>
                {a.url && <a href={a.url} target="_blank" rel="noreferrer" className="text-brand underline">{a.url}</a>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {r.speculative_cap_reason && <p className="text-sm text-muted">{r.speculative_cap_reason}</p>}
    </div>
  )
}

export default function ResultView({ result, answer }) {
  if (!result) return answer ? <Prose text={answer} /> : null
  if (result.type === 'trust') return <div>{answer && <Prose className="mb-3" text={answer} />}<TrustView r={result} hideSummary /></div>
  const skip = result.type === 'info'
  return (
    <div>
      {answer && <Prose text={answer} />}
      {!skip && (
        <WhyPanel>
          <Details data={Object.fromEntries(Object.entries(result).filter(([k]) => !['actions'].includes(k)))} />
        </WhyPanel>
      )}
      {result.actions?.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {result.actions.map((a, i) => <li key={i} className="rounded-lg border border-line bg-white p-2">{a.title}</li>)}
        </ul>
      )}
      {result.sources?.length > 0 && <p className="mt-2 text-xs text-muted">From DISHA notes: {result.sources.map((s) => s.title).join(', ')}</p>}
    </div>
  )
}
