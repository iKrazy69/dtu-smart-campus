import { fmtTime } from '../lib/format.js'
import { SLOT_LABELS, SLOT_STYLES } from '../lib/slots.js'

export function SlotGrid({ slots, selection, onSelect, timezone }) {
  const inSelection = (i) => selection && i >= selection.start && i <= selection.end
  return (
    <div>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-6">
        {slots.map((slot, index) => {
          const disabled = slot.status === 'past' || slot.status === 'blocked'
          return (
            <button
              key={slot.start_at}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(index)}
              aria-pressed={Boolean(inSelection(index))}
              aria-label={`${fmtTime(slot.start_at, timezone)} to ${fmtTime(slot.end_at, timezone)}, ${SLOT_LABELS[slot.status]}`}
              className={`rounded-lg border px-2 py-2 text-left text-xs transition-colors disabled:cursor-not-allowed ${
                inSelection(index) ? 'border-brand-700 bg-brand-700 text-white' : SLOT_STYLES[slot.status]
              }`}
            >
              <span className="block font-semibold tabular-nums">{fmtTime(slot.start_at, timezone)}</span>
              <span className="block opacity-80">{SLOT_LABELS[slot.status]}</span>
            </button>
          )
        })}
      </div>
      <ul className="mt-3 flex flex-wrap gap-3 text-xs text-slate-500" aria-label="Legend">
        {Object.entries(SLOT_LABELS).map(([key, label]) => (
          <li key={key} className="flex items-center gap-1.5">
            <span className={`inline-block size-3 rounded border ${SLOT_STYLES[key]}`} />
            {label}
          </li>
        ))}
      </ul>
    </div>
  )
}
