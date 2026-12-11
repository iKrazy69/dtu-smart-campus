// Shared helpers for the k6 scripts.
import http from 'k6/http'
import { check, fail } from 'k6'

export const BASE = __ENV.BASE_URL || 'http://localhost:8000'
export const API = `${BASE}/api/v1`
export const TENANT = __ENV.TENANT || 'dtu'

export function login(email, password) {
  const res = http.post(`${API}/auth/login`, JSON.stringify({ tenant_slug: TENANT, email, password }), {
    headers: { 'Content-Type': 'application/json' },
    tags: { name: 'login' },
  })
  if (!check(res, { 'login 200': (r) => r.status === 200 })) {
    fail(`login failed for ${email}: ${res.status} ${res.body}`)
  }
  return res.json('access_token')
}

export function auth(token, name) {
  return { headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, tags: { name } }
}

// "YYYY-MM-DD" N days from today in the tenant's zone (Asia/Kolkata, +05:30, no DST).
export function localDate(daysAhead) {
  const now = new Date(Date.now() + 330 * 60000 + daysAhead * 86400000)
  return now.toISOString().slice(0, 10)
}

// ISO time for a local (Kolkata) date and hour.
export function localIso(date, hour, minute = 0) {
  return `${date}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00+05:30`
}
