// Pure functions behind the slot picker (easy to unit test).

// Click behaviour: first click selects one slot; a later click on a slot after
// it extends the selection to a range; any other click starts again.
export function nextSelection(selection, index) {
  if (!selection) return { start: index, end: index }
  if (selection.start === selection.end && index > selection.start) {
    return { start: selection.start, end: index }
  }
  if (selection.start === index && selection.end === index) return null
  return { start: index, end: index }
}

export function describeSelection(slots, selection) {
  if (!selection) return null
  const chosen = slots.slice(selection.start, selection.end + 1)
  if (!chosen.length) return null
  const statuses = new Set(chosen.map((s) => s.status))
  const blocked = ['past', 'blocked', 'mine'].some((s) => statuses.has(s))
  const taken = statuses.has('booked') || statuses.has('held')
  return {
    start_at: chosen[0].start_at,
    end_at: chosen[chosen.length - 1].end_at,
    slotCount: chosen.length,
    canBook: !blocked && !taken,
    canWaitlist: !blocked && taken,
    blocked,
  }
}

export const SLOT_STYLES = {
  available: 'bg-white border-slate-300 text-slate-700 hover:border-brand-600 hover:bg-brand-50',
  booked: 'bg-slate-200 border-slate-200 text-slate-500',
  mine: 'bg-brand-100 border-brand-200 text-brand-800',
  held: 'bg-amber-100 border-amber-200 text-amber-800',
  blocked: 'bg-red-50 border-red-100 text-red-400 line-through',
  past: 'bg-slate-100 border-slate-100 text-slate-400',
}

export const SLOT_LABELS = {
  available: 'Free',
  booked: 'Booked',
  mine: 'Yours',
  held: 'On hold',
  blocked: 'Blocked',
  past: 'Past',
}
