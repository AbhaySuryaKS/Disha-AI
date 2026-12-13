'use client'

function inline(text) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((p, i) => (p.startsWith('**') && p.endsWith('**') ? <b key={i}>{p.slice(2, -2)}</b> : p))
}

export default function Prose({ text, className = '' }) {
  if (!text) return null
  const blocks = text.replace(/\r/g, '').split(/\n{2,}/)
  return (
    <div className={`space-y-2 ${className}`}>
      {blocks.map((b, i) => {
        const lines = b.split('\n').filter(Boolean)
        if (lines.every((l) => /^\s*([-*•]|\d+[.)])\s+/.test(l))) {
          return <ul key={i} className="list-disc space-y-1 pl-5">{lines.map((l, j) => <li key={j}>{inline(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ''))}</li>)}</ul>
        }
        return <p key={i}>{lines.map((l, j) => <span key={j}>{j > 0 && <br />}{inline(l.replace(/^#+\s*/, ''))}</span>)}</p>
      })}
    </div>
  )
}
