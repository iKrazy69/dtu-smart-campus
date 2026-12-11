// Write traffic: book a random free-looking slot, then cancel it.
// Some attempts collide (409) by design; anything else is a failure.
import http from 'k6/http'
import { check, sleep } from 'k6'
import { Counter } from 'k6/metrics'
import { API, auth, localDate, localIso, login } from './common.js'

const created = new Counter('bookings_created')
const conflicts = new Counter('bookings_conflict')
const unexpected = new Counter('bookings_unexpected_status')

export const options = {
  scenarios: {
    book_and_cancel: {
      executor: 'constant-vus',
      vus: 20,
      duration: '60s',
    },
  },
  thresholds: {
    bookings_unexpected_status: ['count==0'],
    'http_req_duration{name:POST /bookings}': ['p(95)<800'],
  },
}

export function setup() {
  const token = login('admin@dtu.example', __ENV.ADMIN_PASSWORD || 'DemoAdmin#2026')
  const resources = http.get(`${API}/resources?limit=100`, auth(token, 'resources')).json('items')
  // Only resources that are open every day, need no approval and have no buffer,
  // so a 409 can only mean "someone else has that slot".
  const usable = resources.filter((r) => {
    if (r.status !== 'active' || r.requires_approval || r.buffer_minutes) return false
    const week = http.get(`${API}/resources/${r.id}/schedule`, auth(token, 'schedule')).json()
    return week.every((d) => !d.is_closed)
  })
  return { token, resourceIds: usable.map((r) => r.id) }
}

export default function (data) {
  const id = data.resourceIds[Math.floor(Math.random() * data.resourceIds.length)]
  const day = localDate(8 + Math.floor(Math.random() * 14))
  const hour = 9 + Math.floor(Math.random() * 9)
  const res = http.post(
    `${API}/bookings`,
    JSON.stringify({
      resource_id: id,
      start_at: localIso(day, hour),
      end_at: localIso(day, hour, 30),
      purpose: 'Load test booking',
    }),
    auth(data.token, 'POST /bookings'),
  )
  if (res.status === 201) {
    created.add(1)
    const cancel = http.post(`${API}/bookings/${res.json('id')}/cancel`, '{}', auth(data.token, 'POST /bookings/{id}/cancel'))
    check(cancel, { 'cancel 200': (r) => r.status === 200 })
  } else if (res.status === 409) {
    conflicts.add(1)
  } else {
    unexpected.add(1)
  }
  sleep(0.2)
}
