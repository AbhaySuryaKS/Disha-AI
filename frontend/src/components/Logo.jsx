'use client'

export function DishaMark({ size = 40, variant = 'solid' }) {
  const isLight = variant === 'light'
  return (
    <span
      style={{ width: size, height: size }}
      className={`inline-flex shrink-0 items-center justify-center overflow-hidden rounded-xl bg-[#faf9f5] ${
        isLight ? 'ring-1 ring-white/25' : 'border border-line shadow-2xs'
      }`}
    >
      <img
        src="/logo.png"
        alt="DISHA AI logo"
        width={size}
        height={size}
        className="h-full w-full scale-[1.08] object-contain"
      />
    </span>
  )
}

export function DishaLogo({ size = 40, variant = 'default' }) {
  const darkPanel = variant === 'inverse'
  return (
    <div className="inline-flex items-center gap-3">
      <DishaMark size={size} variant={darkPanel ? 'light' : 'solid'} />
      <div className="leading-none">
        <div className={`font-serif text-xl font-bold tracking-tight ${darkPanel ? 'text-white' : 'text-ink'}`}>
          DISHA <span className={darkPanel ? 'text-[#e5a653]' : 'text-saffron'}>AI</span>
        </div>
      </div>
    </div>
  )
}
