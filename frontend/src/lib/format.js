// Dates are stored and sent as UTC. They are shown in the university's time zone
// (user.tenant.timezone), not the browser's, so everyone sees the same opening hours.

export function fmtDateTime(iso, timeZone) {
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone,
  }).format(new Date(iso))
}

export function fmtDate(iso, timeZone) {
  return new Intl.DateTimeFormat('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone,
  }).format(new Date(iso))
}

export function fmtTime(iso, timeZone) {
  return new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone,
  }).format(new Date(iso))
}

export function fmtRange(startIso, endIso, timeZone) {
  return `${fmtDate(startIso, timeZone)}, ${fmtTime(startIso, timeZone)}–${fmtTime(endIso, timeZone)}`
}

// "YYYY-MM-DD" of `date` as seen in `timeZone`.
export function isoDateInZone(date, timeZone) {
  return new Intl.DateTimeFormat('en-CA', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    timeZone,
  }).format(date)
}

export function addDays(isoDate, days) {
  const [y, m, d] = isoDate.split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d + days))
  return date.toISOString().slice(0, 10)
}

// Offset of `timeZone` from UTC at instant `date`, in minutes (Asia/Kolkata -> 330).
export function zoneOffsetMinutes(date, timeZone) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', {
      timeZone,
      hourCycle: 'h23',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
      .formatToParts(date)
      .map((p) => [p.type, p.value]),
  )
  const asUtc = Date.UTC(
    Number(parts.year),
    Number(parts.month) - 1,
    Number(parts.day),
    Number(parts.hour),
    Number(parts.minute),
    Number(parts.second),
  )
  return Math.round((asUtc - date.getTime()) / 60000)
}

// "2026-12-12T10:00" meant in `timeZone` -> ISO string in UTC.
export function zonedLocalToIso(local, timeZone) {
  const [datePart, timePart = '00:00'] = local.split('T')
  const [y, m, d] = datePart.split('-').map(Number)
  const [hh, mm] = timePart.split(':').map(Number)
  const guess = Date.UTC(y, m - 1, d, hh, mm)
  const offset = zoneOffsetMinutes(new Date(guess), timeZone)
  let result = guess - offset * 60000
  const corrected = zoneOffsetMinutes(new Date(result), timeZone)
  if (corrected !== offset) result = guess - corrected * 60000
  return new Date(result).toISOString()
}

export function minutesBetween(startIso, endIso) {
  return Math.round((new Date(endIso) - new Date(startIso)) / 60000)
}

export function fmtDuration(minutes) {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (!h) return `${m} min`
  return m ? `${h} h ${m} min` : `${h} h`
}

export const STATUS_LABELS = {
  pending: 'Pending approval',
  confirmed: 'Confirmed',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
  completed: 'Completed',
  no_show: 'No-show',
  waiting: 'Waiting',
  offered: 'Offer open',
  accepted: 'Accepted',
  declined: 'Declined',
  expired: 'Expired',
  active: 'Active',
  maintenance: 'Maintenance',
  inactive: 'Inactive',
}

export const STATUS_TONES = {
  pending: 'amber',
  confirmed: 'green',
  rejected: 'red',
  cancelled: 'slate',
  completed: 'blue',
  no_show: 'red',
  waiting: 'slate',
  offered: 'brand',
  accepted: 'green',
  declined: 'slate',
  expired: 'slate',
  active: 'green',
  maintenance: 'amber',
  inactive: 'slate',
}
