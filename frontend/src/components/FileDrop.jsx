'use client'
import { useRef, useState } from 'react'
import { FileUp, X } from 'lucide-react'

export default function FileDrop({ files, setFiles, multiple = true }) {
  const input = useRef(null)
  const [drag, setDrag] = useState(false)
  const add = (list) => {
    const ok = Array.from(list).filter((f) => /\.(csv|xlsx|xls|pdf)$/i.test(f.name))
    setFiles(multiple ? [...files, ...ok] : ok.slice(0, 1))
  }
  return (
    <div>
      <div
        className={`grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-colors ${
          drag
            ? 'tone-good-box border-brand'
            : 'surface-box hover:border-brand/50'
        }`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files) }}
      >
        <span className="tone-good-box grid h-12 w-12 place-items-center rounded-2xl text-brand shadow-xs">
          <FileUp size={21} />
        </span>
        <p className="mt-3 font-semibold text-ink">Drop statements here or click to browse</p>
        <p className="mt-1 max-w-md text-sm text-muted">
          CSV, Excel, or PDF with a ruled table. Account numbers are masked and the raw file is deleted after reading.
        </p>
        <input ref={input} type="file" accept=".csv,.xlsx,.xls,.pdf" multiple={multiple} hidden onChange={(e) => { add(e.target.files); e.target.value = '' }} />
      </div>
      {files.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-2">
          {files.map((f, i) => (
            <li key={i} className="inline-flex items-center gap-2 rounded-full border border-line bg-card px-3.5 py-1.5 text-sm font-medium shadow-2xs">
              <span>{f.name}</span>
              <button type="button" className="text-muted hover:text-danger" onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label="Remove">
                <X size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
