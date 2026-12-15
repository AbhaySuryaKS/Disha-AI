'use client'
import { formatValue, humanize } from '@/lib/format'

const TITLE_KEYS = ['title', 'name', 'label', 'text', 'kind', 'type']
const HIDE = new Set(['type', 'user_id', 'txn_hash', 'dedupe_key'])

function Primitive({ k, v }) {
  return <span className="num font-semibold">{formatValue(k, v)}</span>
}

function Node({ k, v, depth }) {
  if (v === null || v === undefined || v === '') return null
  if (Array.isArray(v)) {
    if (!v.length) return null
    if (v.every((x) => typeof x !== 'object' || x === null)) return <span>{v.map((x) => formatValue(k, x)).join(', ')}</span>
    return (
      <ul className="space-y-2">
        {v.map((x, i) => {
          const tk = TITLE_KEYS.find((t) => typeof x?.[t] === 'string')
          return (
            <li key={i} className="rounded-xl border border-line bg-card p-2.5">
              {tk && <div className="mb-1 font-semibold">{humanize(x[tk])}</div>}
              <Node k={k} v={tk ? Object.fromEntries(Object.entries(x).filter(([kk]) => kk !== tk)) : x} depth={depth + 1} />
            </li>
          )
        })}
      </ul>
    )
  }
  if (typeof v === 'object') {
    const entries = Object.entries(v).filter(([kk, vv]) => !HIDE.has(kk) && vv !== null && vv !== undefined && vv !== '' && !(Array.isArray(vv) && !vv.length))
    if (!entries.length) return null
    return (
      <dl className={`grid gap-x-4 gap-y-1.5 ${depth ? 'sm:grid-cols-2' : 'sm:grid-cols-2 lg:grid-cols-3'}`}>
        {entries.map(([kk, vv]) => {
          const nested = typeof vv === 'object'
          return (
            <div key={kk} className={nested ? 'sm:col-span-2 lg:col-span-3' : 'flex items-baseline justify-between gap-3 border-b border-dashed border-line py-0.5'}>
              <dt className={nested ? 'label mt-2' : 'text-muted'}>{humanize(kk)}</dt>
              <dd className={nested ? 'mt-1' : 'text-right'}><Node k={kk} v={vv} depth={depth + 1} /></dd>
            </div>
          )
        })}
      </dl>
    )
  }
  if (typeof v === 'string') return <span>{v}</span>
  return <Primitive k={k} v={v} />
}

export default function Details({ data }) {
  return <div className="text-sm"><Node k="" v={data} depth={0} /></div>
}
