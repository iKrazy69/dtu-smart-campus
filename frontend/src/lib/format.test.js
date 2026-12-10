import { describe, expect, it } from 'vitest'
import { addDays, fmtDuration, fmtTime, isoDateInZone, zoneOffsetMinutes, zonedLocalToIso } from './format.js'

describe('time zone helpers', () => {
  it('turns a local time in Kolkata into the right UTC instant', () => {
    expect(zonedLocalToIso('2030-01-07T10:00', 'Asia/Kolkata')).toBe('2030-01-07T04:30:00.000Z')
  })

  it('handles a zone with daylight saving time', () => {
    expect(zonedLocalToIso('2030-07-01T09:00', 'Europe/London')).toBe('2030-07-01T08:00:00.000Z')
    expect(zonedLocalToIso('2030-01-01T09:00', 'Europe/London')).toBe('2030-01-01T09:00:00.000Z')
  })

  it('reports offsets in minutes', () => {
    expect(zoneOffsetMinutes(new Date('2030-01-07T00:00:00Z'), 'Asia/Kolkata')).toBe(330)
  })

  it('formats times in the university zone, not the browser zone', () => {
    expect(fmtTime('2030-01-07T04:30:00Z', 'Asia/Kolkata')).toBe('10:00')
  })

  it('finds the local date of an instant', () => {
    expect(isoDateInZone(new Date('2030-01-06T20:00:00Z'), 'Asia/Kolkata')).toBe('2030-01-07')
  })

  it('adds days across month ends', () => {
    expect(addDays('2030-01-31', 1)).toBe('2030-02-01')
    expect(addDays('2030-03-01', -1)).toBe('2030-02-28')
  })

  it('formats durations', () => {
    expect(fmtDuration(30)).toBe('30 min')
    expect(fmtDuration(90)).toBe('1 h 30 min')
    expect(fmtDuration(120)).toBe('2 h')
  })
})
