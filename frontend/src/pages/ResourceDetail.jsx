import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { errorMessage } from '../api/client.js'
import { bookingsApi, resourcesApi, waitlistApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { SlotGrid } from '../components/SlotGrid.jsx'
import { StatusBadge } from '../components/ui/Badge.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Card, CardBody, CardHeader } from '../components/ui/Card.jsx'
import { Field, Input, Textarea } from '../components/ui/Field.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { Alert, EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { useToast } from '../components/ui/toast-context.js'
import { addDays, fmtDate, fmtDuration, fmtTime, isoDateInZone, minutesBetween } from '../lib/format.js'
import { describeSelection, nextSelection } from '../lib/slots.js'
import { useApi } from '../lib/useApi.js'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

export default function ResourceDetail() {
  const { id } = useParams()
  // A new id means a fresh page: selection and form start empty again.
  return <ResourceDetailPage key={id} id={id} />
}

function ResourceDetailPage({ id }) {
  const { timezone, can } = useAuth()
  const navigate = useNavigate()
  const { notify } = useToast()
  const [today] = useState(() => isoDateInZone(new Date(), timezone))
  const [date, setDateState] = useState(today)
  const [selection, setSelection] = useState(null)
  const [form, setForm] = useState({ purpose: '', attendees: '' })
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState('')

  const resource = useApi(() => resourcesApi.get(id), [id])
  const schedule = useApi(() => resourcesApi.schedule(id), [id])
  const availability = useApi(() => resourcesApi.availability(id, date), [id, date])

  const setDate = (value) => {
    setDateState(value)
    setSelection(null)
    setFormError('')
  }

  const slots = useMemo(() => availability.data?.slots ?? [], [availability.data])
  const picked = describeSelection(slots, selection)
  const minutes = picked ? minutesBetween(picked.start_at, picked.end_at) : 0
  const limits = availability.data

  const submit = async (mode) => {
    setFormError('')
    setSubmitting(true)
    const body = {
      resource_id: id,
      start_at: picked.start_at,
      end_at: picked.end_at,
      purpose: form.purpose.trim(),
      attendees: form.attendees ? Number(form.attendees) : null,
    }
    try {
      if (mode === 'book') {
        const booking = await bookingsApi.create(body)
        navigate(`/bookings/${booking.id}/confirmation`)
      } else {
        await waitlistApi.join(body)
        notify('You joined the waitlist. We will notify you if the time frees up.')
        setSelection(null)
        availability.reload()
      }
    } catch (err) {
      setFormError(errorMessage(err))
      availability.reload()
    } finally {
      setSubmitting(false)
    }
  }

  if (resource.loading) return <LoadingBlock />
  if (resource.error) return <ErrorState message={resource.error} onRetry={resource.reload} />
  const r = resource.data

  return (
    <>
      <p className="mb-2 text-sm"><Link to="/resources" className="text-brand-700 hover:underline">← All resources</Link></p>
      <PageHeader
        title={r.name}
        description={[r.category.name, r.building, r.location].filter(Boolean).join(' · ')}
        actions={r.can_manage && can('resources:schedule') ? <Link className="text-sm font-medium text-brand-700 hover:underline" to={`/manage/resources/${r.id}`}>Manage this resource</Link> : null}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader
              title="Availability"
              description={`Times shown in ${timezone}. Pick a start slot, then an end slot.`}
              actions={
                <div className="flex items-center gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setDate(addDays(date, -1))} disabled={date <= today} aria-label="Previous day">←</Button>
                  <Input type="date" value={date} min={today} onChange={(e) => e.target.value && setDate(e.target.value)} className="w-40" aria-label="Date" />
                  <Button variant="secondary" size="sm" onClick={() => setDate(addDays(date, 1))} aria-label="Next day">→</Button>
                </div>
              }
            />
            <CardBody>
              {availability.loading && <LoadingBlock label="Checking availability…" />}
              {availability.error && <ErrorState message={availability.error} onRetry={availability.reload} />}
              {limits && limits.closed && <EmptyState title="Closed on this day" description="Pick another date." />}
              {limits && !limits.closed && (
                <>
                  <p className="mb-3 text-sm text-slate-600">
                    {fmtDate(`${date}T12:00:00Z`, 'UTC')} · open {fmtTime(limits.open_at, timezone)}–{fmtTime(limits.close_at, timezone)}
                  </p>
                  <SlotGrid slots={slots} selection={selection} onSelect={(i) => setSelection((s) => nextSelection(s, i))} timezone={timezone} />
                </>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="About" />
            <CardBody className="space-y-3 text-sm text-slate-700">
              {r.description && <p>{r.description}</p>}
              <p>Capacity: up to {r.capacity} people</p>
              {r.facilities.length > 0 && <p>Facilities: {r.facilities.join(', ')}</p>}
              {r.status !== 'active' && <p className="flex items-center gap-2">Status: <StatusBadge status={r.status} /></p>}
              {schedule.data && (
                <table className="mt-2 text-sm">
                  <tbody>
                    {schedule.data.map((d) => (
                      <tr key={d.weekday}>
                        <td className="pr-6 text-slate-500">{WEEKDAYS[d.weekday]}</td>
                        <td>{d.is_closed ? 'Closed' : `${d.open_time.slice(0, 5)}–${d.close_time.slice(0, 5)}`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="lg:sticky lg:top-24 lg:self-start">
          <Card>
            <CardHeader title="Your booking" />
            <CardBody className="space-y-4">
              {limits && (
                <ul className="space-y-1 text-xs text-slate-500">
                  <li>Length: {fmtDuration(limits.min_duration_minutes)} to {fmtDuration(limits.max_duration_minutes)}</li>
                  {limits.buffer_minutes > 0 && <li>{limits.buffer_minutes} min gap kept after each booking</li>}
                  {limits.requires_approval && <li>Needs approval by a manager</li>}
                </ul>
              )}
              {!picked && <p className="text-sm text-slate-600">Select one or more slots in the calendar.</p>}
              {picked && (
                <>
                  <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
                    <p className="font-medium text-slate-900">
                      {fmtTime(picked.start_at, timezone)}–{fmtTime(picked.end_at, timezone)}
                    </p>
                    <p className="text-slate-500">{fmtDuration(minutes)}</p>
                  </div>
                  {picked.blocked && <Alert tone="warning">That range includes a time you cannot book. Choose free slots.</Alert>}
                  {picked.canWaitlist && <Alert tone="info">Part of this time is taken. You can join the waitlist and get an offer if it frees up.</Alert>}
                  {limits && minutes > limits.max_duration_minutes && (
                    <Alert tone="warning">That is longer than the {fmtDuration(limits.max_duration_minutes)} limit.</Alert>
                  )}
                  <Field label="Purpose">
                    {(fid) => <Textarea id={fid} value={form.purpose} maxLength={500} onChange={(e) => setForm((f) => ({ ...f, purpose: e.target.value }))} placeholder="e.g. Robotics club weekly meeting" />}
                  </Field>
                  <Field label="Number of people (optional)">
                    {(fid) => <Input id={fid} type="number" min={1} max={r.capacity} value={form.attendees} onChange={(e) => setForm((f) => ({ ...f, attendees: e.target.value }))} />}
                  </Field>
                  {formError && <Alert tone="error">{formError}</Alert>}
                  {picked.canBook && (
                    <Button className="w-full" loading={submitting} disabled={form.purpose.trim().length < 3} onClick={() => submit('book')}>
                      {limits?.requires_approval ? 'Request booking' : 'Book now'}
                    </Button>
                  )}
                  {picked.canWaitlist && (
                    <Button className="w-full" variant="secondary" loading={submitting} disabled={form.purpose.trim().length < 3} onClick={() => submit('waitlist')}>
                      Join waitlist
                    </Button>
                  )}
                </>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  )
}
