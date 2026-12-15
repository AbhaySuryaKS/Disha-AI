'use client'
import { CheckCircle2, ExternalLink, ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { humanize } from '@/lib/format'
import { Chip, WhyPanel } from './ui'
import Details from './Details'
import Prose from './Prose'

const TONE = { likely_scam: 'bad', high_risk: 'bad', caution: 'warn', no_red_flags_found: 'good' }
const TEXT = { likely_scam: 'Likely a scam', high_risk: 'High risk', caution: 'Caution', no_red_flags_found: 'No red flags found' }

export function TrustView({ r, hideSummary }) {
  const tone = TONE[r.verdict] || 'neutral'
  const VerdictIcon = tone === 'bad' ? ShieldAlert : tone === 'warn' ? ShieldQuestion : ShieldCheck
  const box = tone === 'bad' ? 'tone-bad-box' : tone === 'warn' ? 'tone-warn-box' : 'tone-good-box'
  const score = Math.max(0, Math.min(100, Math.round(r.risk_score || 0)))

  return (
    <div className="space-y-3.5">
      {r.summary && !hideSummary && <Prose text={r.summary} />}

      <div className={`rounded-xl p-3.5 ${box}`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold">
            <VerdictIcon size={18} />
            <span>{TEXT[r.verdict] || humanize(r.verdict)}</span>
          </div>
          <span className="num text-xs font-bold">Risk score {score}/100</span>
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-card/70">
          <div
            className={`h-full rounded-full ${tone === 'bad' ? 'bg-danger' : tone === 'warn' ? 'bg-saffron' : 'bg-brand'}`}
            style={{ width: `${score}%` }}
          />
        </div>
        <p className="mt-1.5 text-xs opacity-85">
          This is a red-flag check, never a promise that something is safe.
        </p>
      </div>

      {r.flags?.length > 0 && (
        <ul className="space-y-1.5 text-sm">
          {r.flags.map((f) => (
            <li key={f.id} className="surface-box flex items-start gap-2 rounded-lg px-3 py-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
              <span>{f.text}</span>
            </li>
          ))}
        </ul>
      )}

      {r.returns?.length > 0 && (
        <p className="surface-box rounded-lg px-3 py-2 text-sm">
          Promised returns: <b>{r.returns.map((x) => `${x.text} (about ${Math.round(x.annual_pct)}% a year)`).join(', ')}</b>
        </p>
      )}

      {r.crypto_note && <p className="tone-warn-box rounded-xl p-3 text-sm">{r.crypto_note}</p>}

      {r.how_to_verify?.length > 0 && (
        <div className="text-sm">
          <div className="label mb-1.5">How to verify</div>
          <ul className="list-disc space-y-1 pl-5 text-muted">
            {r.how_to_verify.map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </div>
      )}

      {r.alternatives?.length > 0 && (
        <div className="text-sm">
          <div className="label mb-1.5">Regulated alternatives</div>
          <div className="grid gap-2 sm:grid-cols-2">
            {r.alternatives.map((a) => (
              <div key={a.name} className="surface-box rounded-xl p-3">
                <div className="font-semibold text-ink">
                  {a.name} <span className="font-normal text-muted">({a.regulator})</span>
                </div>
                <div className="mt-0.5 text-xs leading-relaxed text-muted">{a.note}</div>
                {a.url && (
                  <a href={a.url} target="_blank" rel="noreferrer" className="mt-1.5 inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
                    <ExternalLink size={11} /> Visit source
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {r.speculative_cap_reason && <p className="text-xs text-muted">{r.speculative_cap_reason}</p>}
    </div>
  )
}

export default function ResultView({ result, answer }) {
  if (!result) return answer ? <Prose text={answer} /> : null
  if (result.type === 'trust') return <div>{answer && <Prose className="mb-3" text={answer} />}<TrustView r={result} hideSummary /></div>
  const skip = result.type === 'info'
  const decision = result.decision
  return (
    <div className="space-y-3">
      {decision && !skip && (
        <div className="flex flex-wrap items-center gap-2">
          <Chip tone={['not_now', 'wait_or_cheaper', 'no_increase', 'not_feasible'].includes(decision) ? 'warn' : 'good'}>
            {humanize(decision)}
          </Chip>
          {result.type && <span className="text-xs font-medium text-muted">{humanize(result.type)}</span>}
        </div>
      )}
      {answer && <Prose text={answer} />}
      {!skip && (
        <WhyPanel>
          <Details data={Object.fromEntries(Object.entries(result).filter(([k]) => !['actions'].includes(k)))} />
        </WhyPanel>
      )}
      {result.actions?.length > 0 && (
        <ul className="space-y-1.5 text-sm">
          {result.actions.map((a, i) => (
            <li key={i} className="surface-box flex items-center gap-2 rounded-xl px-3 py-2 font-medium">
              <CheckCircle2 size={15} className="shrink-0 text-brand" />
              <span>{a.title}</span>
            </li>
          ))}
        </ul>
      )}
      {result.sources?.length > 0 && (
        <p className="text-xs text-muted">
          From DISHA notes: {result.sources.map((s) => s.title).join(', ')}
        </p>
      )}
    </div>
  )
}
