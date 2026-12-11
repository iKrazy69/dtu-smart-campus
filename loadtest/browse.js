// Read-heavy traffic: what most users do most of the time.
// Each virtual user: list resources, open one resource's availability for a
// few days, look at their bookings and their unread notifications.
import http from 'k6/http'
import { check, sleep } from 'k6'
import { API, auth, localDate, login } from './common.js'

export const options = {
  scenarios: {
    browse: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '20s', target: 25 },
        { duration: '60s', target: 25 },
        { duration: '20s', target: 50 },
        { duration: '40s', target: 50 },
        { duration: '10s', target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
  },
}

export function setup() {
  const password = __ENV.STUDENT_PASSWORD || 'DemoStudent#2026'
  const tokens = ['student', 'student2', 'student3'].map((u) => login(`${u}@dtu.example`, password))
  const resources = http.get(`${API}/resources?limit=100`, auth(tokens[0], 'resources')).json('items')
  return { tokens, resourceIds: resources.map((r) => r.id) }
}

export default function (data) {
  const token = data.tokens[__VU % data.tokens.length]
  const list = http.get(`${API}/resources?limit=50`, auth(token, 'GET /resources'))
  check(list, { 'resources 200': (r) => r.status === 200 })

  const id = data.resourceIds[Math.floor(Math.random() * data.resourceIds.length)]
  const day = localDate(1 + Math.floor(Math.random() * 7))
  const slots = http.get(`${API}/resources/${id}/availability?date=${day}`, auth(token, 'GET /availability'))
  check(slots, { 'availability 200': (r) => r.status === 200 })

  const mine = http.get(`${API}/bookings/me`, auth(token, 'GET /bookings/me'))
  check(mine, { 'my bookings 200': (r) => r.status === 200 })

  const unread = http.get(`${API}/notifications/unread-count`, auth(token, 'GET /notifications/unread-count'))
  check(unread, { 'unread 200': (r) => r.status === 200 })

  sleep(Math.random() * 2 + 0.5)
}
