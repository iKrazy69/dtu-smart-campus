import { describe, expect, it } from 'vitest'
import { describeSelection, nextSelection } from './slots.js'

const slot = (h, status = 'available') => ({
  start_at: `2030-01-07T${String(h).padStart(2, '0')}:00:00Z`,
  end_at: `2030-01-07T${String(h + 1).padStart(2, '0')}:00:00Z`,
  status,
})

describe('nextSelection', () => {
  it('starts, extends, and resets a selection', () => {
    let s = nextSelection(null, 2)
    expect(s).toEqual({ start: 2, end: 2 })
    s = nextSelection(s, 4)
    expect(s).toEqual({ start: 2, end: 4 })
    s = nextSelection(s, 1)
    expect(s).toEqual({ start: 1, end: 1 })
  })

  it('clicking an earlier slot starts again instead of extending backwards', () => {
    expect(nextSelection({ start: 3, end: 3 }, 1)).toEqual({ start: 1, end: 1 })
  })

  it('clicking the single selected slot clears it', () => {
    expect(nextSelection({ start: 3, end: 3 }, 3)).toBeNull()
  })
})

describe('describeSelection', () => {
  it('allows booking a free range', () => {
    const slots = [slot(9), slot(10), slot(11)]
    const d = describeSelection(slots, { start: 0, end: 1 })
    expect(d.canBook).toBe(true)
    expect(d.canWaitlist).toBe(false)
    expect(d.start_at).toBe(slots[0].start_at)
    expect(d.end_at).toBe(slots[1].end_at)
  })

  it('offers the waitlist when part of the range is taken', () => {
    const d = describeSelection([slot(9), slot(10, 'booked')], { start: 0, end: 1 })
    expect(d.canBook).toBe(false)
    expect(d.canWaitlist).toBe(true)
  })

  it('refuses ranges that include past, blocked or own slots', () => {
    for (const status of ['past', 'blocked', 'mine']) {
      const d = describeSelection([slot(9), slot(10, status)], { start: 0, end: 1 })
      expect(d.canBook).toBe(false)
      expect(d.canWaitlist).toBe(false)
      expect(d.blocked).toBe(true)
    }
  })

  it('returns null without a selection', () => {
    expect(describeSelection([slot(9)], null)).toBeNull()
  })
})
