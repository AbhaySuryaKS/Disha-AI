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
        className={`grid cursor-pointer place-items-center rounded-xl border-2 border-dashed px-4 py-8 text-center transition-colors ${drag ? 'border-brand bg-brand-soft' : 'border-line bg-[#faf6ec]'}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files) }}
      >
        <FileUp className="text-brand" />
        <p className="mt-2 font-semibold">Drop statements here or click to browse</p>
        <p className="text-sm text-muted">CSV, Excel or PDF with a ruled table. Account numbers are masked and the raw file is deleted after reading.</p>
        <input ref={input} type="file" accept=".csv,.xlsx,.xls,.pdf" multiple={multiple} hidden onChange={(e) => { add(e.target.files); e.target.value = '' }} />
      </div>
      {files.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-2">
          {files.map((f, i) => (
            <li key={i} className="flex items-center gap-1 rounded-full border border-line bg-white px-3 py-1 text-sm">
              {f.name}
              <button onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label="Remove"><X size={14} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
