// The double-booking race, under load: many users press "Book" for the SAME
// slot at the same moment. Exactly one request may succeed (201); all others
// must be 409. Any 5xx or a second 201 is a failure.
//
// Runs several rounds; each round uses a different slot.
import http from 'k6/http'
import { check } from 'k6'
import { Counter } from 'k6/metrics'
import exec from 'k6/execution'
import { API, auth, localDate, localIso, login } from './common.js'

const created = new Counter('bookings_created')
const conflicts = new Counter('bookings_conflict')
const unexpected = new Counter('bookings_unexpected_status')

const RACERS = Number(__ENV.RACERS || 50)
const ROUNDS = Number(__ENV.ROUNDS || 5)

const scenarios = {}
for (let round = 0; round < ROUNDS; round++) {
  scenarios[`round_${round}`] = {
    executor: 'per-vu-iterations',
    vus: RACERS,
    iterations: 1,
    startTime: `${round * 5}s`,
    env: { ROUND: String(round) },
  }
}

export const options = {
  scenarios,
  thresholds: {
    bookings_unexpected_status: ['count==0'],
    [`bookings_created`]: [`count==${ROUNDS}`],
  },
}

export function setup() {
  const token = login('admin@dtu.example', __ENV.ADMIN_PASSWORD || 'DemoAdmin#2026')
  const resources = http.get(`${API}/resources?q=Lecture%20Room%20LR-204`, auth(token, 'resources')).json('items')
  return { token, resourceId: resources[0].id, day: localDate(5) }
}

export default function (data) {
  const round = Number(__ENV.ROUND)
  const hour = 9 + round // one slot per round: 09:00, 10:00, ...
  const body = JSON.stringify({
    resource_id: data.resourceId,
    start_at: localIso(data.day, hour),
    end_at: localIso(data.day, hour + 1),
    purpose: `Load test race round ${round}`,
  })
  const res = http.post(`${API}/bookings`, body, auth(data.token, 'POST /bookings (race)'))
  if (res.status === 201) created.add(1)
  else if (res.status === 409) conflicts.add(1)
  else unexpected.add(1, { status: String(res.status) })
  check(res, { '201 or 409': (r) => r.status === 201 || r.status === 409 })
  if (exec.vu.idInTest === 1 && res.status >= 500) console.error(res.body)
}

export function teardown(data) {
  // Independent check through the API: one confirmed booking per raced slot.
  const list = http.get(
    `${API}/bookings?resource_id=${data.resourceId}&status=confirmed&limit=100`,
    auth(data.token, 'verify'),
  ).json('items')
  const raced = list.filter((b) => b.purpose.startsWith('Load test race round'))
  console.log(`confirmed race bookings in the database: ${raced.length} (expected ${ROUNDS})`)
}
