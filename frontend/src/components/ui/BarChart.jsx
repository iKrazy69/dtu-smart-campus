// Plain CSS bars: enough for this dashboard, no chart library to download.
export function BarChart({ data, valueLabel = (v) => v, height = 160, label }) {
  const max = Math.max(1, ...data.map((d) => d.value))
  return (
    <figure aria-label={label}>
      <div className="flex items-end gap-1" style={{ height }}>
        {data.map((d) => (
          <div key={d.label} className="group relative flex h-full flex-1 flex-col justify-end">
            <div
              className="rounded-t bg-brand-600/80 transition-colors group-hover:bg-brand-700"
              style={{ height: `${(d.value / max) * 100}%`, minHeight: d.value ? 2 : 0 }}
              title={`${d.label}: ${valueLabel(d.value)}`}
            />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-1 text-[10px] text-slate-500">
        {data.map((d, i) => (
          <span key={d.label} className="flex-1 truncate text-center">
            {data.length <= 12 || i % Math.ceil(data.length / 12) === 0 ? d.short ?? d.label : ''}
          </span>
        ))}
      </div>
    </figure>
  )
}

export function MeterBar({ percent }) {
  const value = Math.max(0, Math.min(100, percent))
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-100" role="meter" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-brand-600" style={{ width: `${value}%` }} />
      </div>
      <span className="tabular-nums text-xs text-slate-600">{value}%</span>
    </div>
  )
}
