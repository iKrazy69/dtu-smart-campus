import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { errorMessage } from '../../api/client.js'
import { categoriesApi, resourcesApi, usersApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { Button } from '../../components/ui/Button.jsx'
import { Card, CardBody, CardHeader } from '../../components/ui/Card.jsx'
import { Checkbox, Field, Input, Select, Textarea } from '../../components/ui/Field.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { Alert, EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { useToast } from '../../components/ui/toast-context.js'
import { fmtRange, isoDateInZone, zonedLocalToIso } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const EMPTY = {
  name: '',
  category_id: '',
  capacity: 10,
  building: '',
  location: '',
  description: '',
  facilities: '',
  status: 'active',
  requires_approval: false,
  opening_time: '08:00',
  closing_time: '20:00',
  max_duration_minutes: '',
  buffer_minutes: '',
  advance_booking_days: '',
  cancellation_deadline_hours: '',
}
const OVERRIDES = [
  ['max_duration_minutes', 'Longest booking (min)'],
  ['buffer_minutes', 'Gap after bookings (min)'],
  ['advance_booking_days', 'Book up to (days ahead)'],
  ['cancellation_deadline_hours', 'Cancel up to (hours before)'],
]

function toForm(r) {
  return {
    ...EMPTY,
    ...Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v ?? ''])),
    category_id: r.category.id,
    facilities: r.facilities.join(', '),
    opening_time: r.opening_time.slice(0, 5),
    closing_time: r.closing_time.slice(0, 5),
  }
}

function toBody(form) {
  const body = {
    ...form,
    capacity: Number(form.capacity),
    facilities: form.facilities.split(',').map((f) => f.trim()).filter(Boolean),
  }
  for (const [key] of OVERRIDES) body[key] = form[key] === '' ? null : Number(form[key])
  for (const key of ['building', 'location', 'description']) body[key] = form[key] || null
  delete body.id
  return Object.fromEntries(Object.entries(body).filter(([k]) => k in EMPTY))
}

function DetailsForm({ resource, onSaved }) {
  const navigate = useNavigate()
  const { notify } = useToast()
  const categories = useApi(() => categoriesApi.list(), [])
  const [form, setForm] = useState(resource ? toForm(resource) : EMPTY)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  const categoryId = form.category_id || categories.data?.[0]?.id || ''

  const save = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const body = toBody({ ...form, category_id: categoryId })
      if (resource) {
        onSaved(await resourcesApi.update(resource.id, body))
        notify('Resource saved.')
      } else {
        const created = await resourcesApi.create(body)
        notify('Resource created.')
        navigate(`/manage/resources/${created.id}`, { replace: true })
      }
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (categories.data && categories.data.length === 0) {
    return <EmptyState title="Create a category first" action={<Link to="/manage/resources" className="text-brand-700 underline">Go to categories</Link>} />
  }

  return (
    <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
      {error && <div className="sm:col-span-2"><Alert tone="error">{error}</Alert></div>}
      <Field label="Name">{(id) => <Input id={id} value={form.name} onChange={set('name')} maxLength={150} required />}</Field>
      <Field label="Category">
        {(id) => (
          <Select id={id} value={categoryId} onChange={set('category_id')}>
            {(categories.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        )}
      </Field>
      <Field label="Capacity (people)">{(id) => <Input id={id} type="number" min={1} value={form.capacity} onChange={set('capacity')} />}</Field>
      <Field label="Status">
        {(id) => (
          <Select id={id} value={form.status} onChange={set('status')}>
            <option value="active">Active</option>
            <option value="maintenance">Maintenance (visible, not bookable)</option>
            <option value="inactive">Inactive (hidden)</option>
          </Select>
        )}
      </Field>
      <Field label="Building">{(id) => <Input id={id} value={form.building} onChange={set('building')} maxLength={150} />}</Field>
      <Field label="Location">{(id) => <Input id={id} value={form.location} onChange={set('location')} maxLength={255} />}</Field>
      <Field label="Opens at">{(id) => <Input id={id} type="time" value={form.opening_time} onChange={set('opening_time')} />}</Field>
      <Field label="Closes at">{(id) => <Input id={id} type="time" value={form.closing_time} onChange={set('closing_time')} />}</Field>
      <Field label="Facilities" hint="Comma separated, e.g. Projector, AC" className="sm:col-span-2">
        {(id) => <Input id={id} value={form.facilities} onChange={set('facilities')} />}
      </Field>
      <Field label="Description" className="sm:col-span-2">{(id) => <Textarea id={id} value={form.description} onChange={set('description')} maxLength={2000} />}</Field>
      <div className="sm:col-span-2"><Checkbox label="Bookings need approval by a manager" checked={form.requires_approval} onChange={set('requires_approval')} /></div>
      <p className="text-sm font-medium text-slate-700 sm:col-span-2">Rule overrides (leave empty to use the university's rules)</p>
      {OVERRIDES.map(([key, label]) => (
        <Field key={key} label={label}>{(id) => <Input id={id} type="number" min={0} value={form[key]} onChange={set(key)} />}</Field>
      ))}
      <div className="sm:col-span-2"><Button type="submit" loading={busy}>{resource ? 'Save changes' : 'Create resource'}</Button></div>
    </form>
  )
}

function ManagersCard({ resource, onSaved }) {
  const { notify } = useToast()
  const managers = useApi(() => usersApi.list({ role: 'manager', is_active: true, limit: 100 }), [])
  const [chosen, setChosen] = useState(() => new Set(resource.managers.map((m) => m.id)))
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      const list = await resourcesApi.setManagers(resource.id, [...chosen])
      onSaved({ ...resource, managers: list })
      notify('Managers saved.')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader title="Managers" description="Managers can set hours, block times, approve and check in." />
      <CardBody className="space-y-3">
        {managers.loading && <LoadingBlock />}
        {managers.data?.items.length === 0 && <p className="text-sm text-slate-500">No users with the manager role yet. Create one under Users.</p>}
        {(managers.data?.items ?? []).map((m) => (
          <Checkbox
            key={m.id}
            className="flex"
            label={`${m.full_name} (${m.email})`}
            checked={chosen.has(m.id)}
            onChange={(e) =>
              setChosen((s) => {
                const next = new Set(s)
                if (e.target.checked) next.add(m.id)
                else next.delete(m.id)
                return next
              })
            }
          />
        ))}
        <Button onClick={save} loading={busy}>Save managers</Button>
      </CardBody>
    </Card>
  )
}

function ScheduleCard({ resource }) {
  const { notify } = useToast()
  const schedule = useApi(() => resourcesApi.schedule(resource.id), [resource.id])
  const [edits, setEdits] = useState(null)
  const [busy, setBusy] = useState(false)
  const days =
    edits ??
    schedule.data?.map((d) => ({ ...d, open_time: d.open_time?.slice(0, 5) ?? '', close_time: d.close_time?.slice(0, 5) ?? '' })) ??
    null
  const setDays = (update) => setEdits(update(days))
  const update = (weekday, changes) => setDays((list) => list.map((d) => (d.weekday === weekday ? { ...d, ...changes, custom: true } : d)))
  const save = async () => {
    setBusy(true)
    try {
      const payload = days
        .filter((d) => d.custom)
        .map((d) => (d.is_closed ? { weekday: d.weekday, is_closed: true } : { weekday: d.weekday, is_closed: false, open_time: d.open_time, close_time: d.close_time }))
      await resourcesApi.setSchedule(resource.id, payload)
      notify('Weekly hours saved.')
      setEdits(null)
      schedule.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader title="Weekly hours" description={`Default: ${resource.opening_time.slice(0, 5)}–${resource.closing_time.slice(0, 5)} every day. Change a day to override it.`} />
      <CardBody>
        {!days && <LoadingBlock />}
        {days && (
          <div className="space-y-2">
            {days.map((d) => (
              <div key={d.weekday} className="flex flex-wrap items-center gap-3 text-sm">
                <span className="w-24 font-medium text-slate-700">{WEEKDAYS[d.weekday]}</span>
                <Checkbox label="Closed" checked={d.is_closed} onChange={(e) => update(d.weekday, { is_closed: e.target.checked, open_time: d.open_time || '08:00', close_time: d.close_time || '20:00' })} />
                {!d.is_closed && (
                  <>
                    <Input type="time" className="w-32" value={d.open_time} onChange={(e) => update(d.weekday, { open_time: e.target.value })} aria-label={`${WEEKDAYS[d.weekday]} opens`} />
                    <span>to</span>
                    <Input type="time" className="w-32" value={d.close_time} onChange={(e) => update(d.weekday, { close_time: e.target.value })} aria-label={`${WEEKDAYS[d.weekday]} closes`} />
                  </>
                )}
                {d.custom && (
                  <button type="button" className="text-xs text-slate-500 underline" onClick={() => setDays((list) => list.map((x) => (x.weekday === d.weekday ? { ...x, custom: false, is_closed: false, open_time: resource.opening_time.slice(0, 5), close_time: resource.closing_time.slice(0, 5) } : x)))}>
                    use default
                  </button>
                )}
              </div>
            ))}
            <Button onClick={save} loading={busy} className="mt-2">Save hours</Button>
          </div>
        )}
      </CardBody>
    </Card>
  )
}

function BlocksCard({ resource }) {
  const { timezone } = useAuth()
  const { notify } = useToast()
  const blocks = useApi(() => resourcesApi.blocks(resource.id, { start: new Date().toISOString() }), [resource.id])
  const [form, setForm] = useState(() => {
    const today = isoDateInZone(new Date(), timezone)
    return { start: `${today}T09:00`, end: `${today}T12:00`, kind: 'maintenance', reason: '' }
  })
  const [conflicts, setConflicts] = useState(null)
  const [busy, setBusy] = useState(false)

  const create = async (cancelConflicting = false) => {
    setBusy(true)
    try {
      await resourcesApi.createBlock(resource.id, {
        start_at: zonedLocalToIso(form.start, timezone),
        end_at: zonedLocalToIso(form.end, timezone),
        kind: form.kind,
        reason: form.reason || null,
        cancel_conflicting: cancelConflicting,
      })
      setConflicts(null)
      notify(cancelConflicting ? 'Blocked, and the clashing bookings were cancelled.' : 'Time blocked.')
      blocks.reload()
    } catch (err) {
      const body = err.response?.data?.error
      if (err.response?.status === 409 && Array.isArray(body?.details)) setConflicts(body.details)
      else notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }
  const remove = async (block) => {
    try {
      await resourcesApi.deleteBlock(resource.id, block.id)
      notify('Block removed.')
      blocks.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
    }
  }

  return (
    <Card>
      <CardHeader title="Blocked times" description={`Maintenance or other closures. Times in ${timezone}.`} />
      <CardBody className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="From">{(id) => <Input id={id} type="datetime-local" value={form.start} onChange={(e) => setForm((f) => ({ ...f, start: e.target.value }))} />}</Field>
          <Field label="To">{(id) => <Input id={id} type="datetime-local" value={form.end} onChange={(e) => setForm((f) => ({ ...f, end: e.target.value }))} />}</Field>
          <Field label="Type">
            {(id) => (
              <Select id={id} value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value }))}>
                <option value="maintenance">Maintenance</option>
                <option value="blocked">Other closure</option>
              </Select>
            )}
          </Field>
          <Field label="Reason">{(id) => <Input id={id} value={form.reason} maxLength={500} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} />}</Field>
        </div>
        <Button onClick={() => create(false)} loading={busy}>Block this time</Button>
        {conflicts && (
          <Alert tone="warning">
            <p className="font-medium">{conflicts.length} booking(s) overlap this time:</p>
            <ul className="my-2 list-disc pl-5">
              {conflicts.map((c) => <li key={c.booking_id}>{fmtRange(c.start_at, c.end_at, timezone)} ({c.status})</li>)}
            </ul>
            <Button variant="danger" size="sm" onClick={() => create(true)} loading={busy}>Block anyway and cancel them</Button>
          </Alert>
        )}
        <ul className="divide-y divide-slate-100 text-sm">
          {(blocks.data ?? []).map((b) => (
            <li key={b.id} className="flex items-center justify-between py-2">
              <span>
                {fmtRange(b.start_at, b.end_at, timezone)} · {b.kind}
                {b.reason && <span className="text-slate-500"> · {b.reason}</span>}
              </span>
              <Button size="sm" variant="ghost" onClick={() => remove(b)}>Remove</Button>
            </li>
          ))}
          {blocks.data?.length === 0 && <li className="py-2 text-slate-500">No upcoming blocks.</li>}
        </ul>
      </CardBody>
    </Card>
  )
}

export default function ResourceEditor() {
  const { id } = useParams()
  const { can } = useAuth()
  const admin = can('resources:write')
  const resource = useApi(() => (id ? resourcesApi.get(id) : Promise.resolve(null)), [id])

  if (!id) {
    return (
      <>
        <PageHeader title="New resource" />
        <Card><CardBody><DetailsForm resource={null} /></CardBody></Card>
      </>
    )
  }
  if (resource.loading) return <LoadingBlock />
  if (resource.error) return <ErrorState message={resource.error} onRetry={resource.reload} />
  const r = resource.data
  if (!r.can_manage) return <EmptyState title="You do not manage this resource" />

  return (
    <>
      <p className="mb-2 text-sm"><Link to="/manage/resources" className="text-brand-700 hover:underline">← Resources</Link></p>
      <PageHeader title={r.name} description={r.category.name} actions={<Link to={`/resources/${r.id}`} className="text-sm font-medium text-brand-700 hover:underline">View calendar</Link>} />
      <div className="space-y-6">
        {admin && (
          <Card>
            <CardHeader title="Details" />
            <CardBody><DetailsForm key={r.id} resource={r} onSaved={resource.setData} /></CardBody>
          </Card>
        )}
        {admin && <ManagersCard key={`m-${r.id}`} resource={r} onSaved={resource.setData} />}
        <ScheduleCard resource={r} />
        <BlocksCard resource={r} />
      </div>
    </>
  )
}
