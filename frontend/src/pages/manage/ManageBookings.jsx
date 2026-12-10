import { useState } from 'react'
import { errorMessage } from '../../api/client.js'
import { bookingsApi, resourcesApi, waitlistApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { StatusBadge } from '../../components/ui/Badge.jsx'
import { Button } from '../../components/ui/Button.jsx'
import { Card } from '../../components/ui/Card.jsx'
import { Field, Input, Select } from '../../components/ui/Field.jsx'
import { Modal } from '../../components/ui/Modal.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { Tabs } from '../../components/ui/Tabs.jsx'
import { useToast } from '../../components/ui/toast-context.js'
import { fmtRange, zonedLocalToIso } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

const STATUSES = ['pending', 'confirmed', 'completed', 'no_show', 'cancelled', 'rejected']

function DecisionModal({ action, onClose, onDone, timezone }) {
  const { notify } = useToast()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  if (!action) return null
  const { kind, booking } = action
  const labels = { approve: 'Approve request', reject: 'Reject request', cancel: 'Cancel booking' }
  const run = async () => {
    setBusy(true)
    try {
      if (kind === 'approve') await bookingsApi.approve(booking.id, note)
      if (kind === 'reject') await bookingsApi.reject(booking.id, note)
      if (kind === 'cancel') await bookingsApi.cancel(booking.id, note)
      notify(`${labels[kind]}: done.`)
      onDone()
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      open
      title={labels[kind]}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Back</Button>
          <Button variant={kind === 'approve' ? 'primary' : 'danger'} loading={busy} onClick={run}>{labels[kind]}</Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-slate-600">
        {booking.user.full_name} · {booking.resource.name} · {fmtRange(booking.start_at, booking.end_at, timezone)}
        <br />
        <span className="text-slate-500">{booking.purpose}</span>
      </p>
      <Field label={kind === 'approve' ? 'Note to the student (optional)' : 'Reason (shown to the student)'}>
        {(id) => <Input id={id} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}
      </Field>
    </Modal>
  )
}

function BookingsTable({ query, timezone, onAction }) {
  const { notify } = useToast()
  const checkIn = async (b) => {
    try {
      await bookingsApi.manualCheckin(b.id)
      notify('Checked in.')
      query.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
    }
  }
  if (query.loading) return <LoadingBlock />
  if (query.error) return <ErrorState message={query.error} onRetry={query.reload} />
  return (
    <Table
      rows={query.data.items}
      empty={<EmptyState title="No bookings match" />}
      columns={[
        { key: 'when', label: 'When', render: (b) => <span className="whitespace-nowrap">{fmtRange(b.start_at, b.end_at, timezone)}</span> },
        { key: 'resource', label: 'Resource', render: (b) => b.resource.name },
        { key: 'user', label: 'Booked by', render: (b) => <><span className="block">{b.user.full_name}</span><span className="text-xs text-slate-500">{b.user.email}</span></> },
        { key: 'purpose', label: 'Purpose', render: (b) => <span className="line-clamp-2 max-w-xs">{b.purpose}</span> },
        { key: 'status', label: 'Status', render: (b) => <><StatusBadge status={b.status} />{b.checked_in_at && <span className="mt-1 block text-xs text-emerald-700">Checked in</span>}</> },
        {
          key: 'actions',
          label: '',
          className: 'text-right',
          render: (b) => (
            <div className="flex justify-end gap-1">
              {b.can_review && <Button size="sm" onClick={() => onAction({ kind: 'approve', booking: b })}>Approve</Button>}
              {b.can_review && <Button size="sm" variant="secondary" onClick={() => onAction({ kind: 'reject', booking: b })}>Reject</Button>}
              {b.status === 'confirmed' && !b.checked_in_at && new Date(b.end_at) > new Date() && (
                <Button size="sm" variant="secondary" onClick={() => checkIn(b)}>Check in</Button>
              )}
              {b.can_cancel && b.status === 'confirmed' && <Button size="sm" variant="ghost" onClick={() => onAction({ kind: 'cancel', booking: b })}>Cancel</Button>}
            </div>
          ),
        },
      ]}
    />
  )
}

function WaitlistTable({ timezone }) {
  const list = useApi(() => waitlistApi.staff({}), [])
  if (list.loading) return <LoadingBlock />
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />
  return (
    <Table
      rows={list.data}
      empty={<EmptyState title="Nobody is waiting" />}
      columns={[
        { key: 'when', label: 'Wanted time', render: (e) => fmtRange(e.start_at, e.end_at, timezone) },
        { key: 'resource', label: 'Resource', render: (e) => e.resource.name },
        { key: 'user', label: 'Person', render: (e) => e.user.full_name },
        { key: 'position', label: 'Position', render: (e) => e.position ?? '–' },
        { key: 'status', label: 'Status', render: (e) => <StatusBadge status={e.status} /> },
      ]}
    />
  )
}

export default function ManageBookings() {
  const { timezone, can } = useAuth()
  const { notify } = useToast()
  const [tab, setTab] = useState('pending')
  const [filters, setFilters] = useState({ status: '', resource_id: '', from: '', to: '' })
  const [action, setAction] = useState(null)
  const resources = useApi(() => resourcesApi.list({ managed: !can('resources:write'), limit: 100 }), [])

  const params =
    tab === 'pending'
      ? { status: 'pending', limit: 100 }
      : {
          status: filters.status || undefined,
          resource_id: filters.resource_id || undefined,
          start: filters.from ? zonedLocalToIso(`${filters.from}T00:00`, timezone) : undefined,
          end: filters.to ? zonedLocalToIso(`${filters.to}T23:59`, timezone) : undefined,
          limit: 100,
        }
  const bookings = useApi(() => bookingsApi.list(params), [tab, JSON.stringify(params)])

  const exportCsv = async () => {
    try {
      const blob = await bookingsApi.exportCsv({ start: params.start, end: params.end })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'bookings.csv'
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      notify(errorMessage(err), 'error')
    }
  }

  return (
    <>
      <PageHeader
        title="Approvals & bookings"
        description={can('resources:write') ? 'All resources in your university.' : 'Bookings for the resources you manage.'}
        actions={can('reports:export') ? <Button variant="secondary" onClick={exportCsv}>Export CSV</Button> : null}
      />
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { value: 'pending', label: 'Pending approval', count: tab === 'pending' ? bookings.data?.total : undefined },
          { value: 'all', label: 'All bookings' },
          { value: 'waitlist', label: 'Waitlist' },
        ]}
      />
      {tab === 'all' && (
        <div className="mb-4 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-4">
          <Field label="Status">
            {(id) => (
              <Select id={id} value={filters.status} onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}>
                <option value="">Any</option>
                {STATUSES.map((s) => <option key={s} value={s}>{s.replace('_', '-')}</option>)}
              </Select>
            )}
          </Field>
          <Field label="Resource">
            {(id) => (
              <Select id={id} value={filters.resource_id} onChange={(e) => setFilters((f) => ({ ...f, resource_id: e.target.value }))}>
                <option value="">All</option>
                {(resources.data?.items ?? []).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </Select>
            )}
          </Field>
          <Field label="From">{(id) => <Input id={id} type="date" value={filters.from} onChange={(e) => setFilters((f) => ({ ...f, from: e.target.value }))} />}</Field>
          <Field label="To">{(id) => <Input id={id} type="date" value={filters.to} onChange={(e) => setFilters((f) => ({ ...f, to: e.target.value }))} />}</Field>
        </div>
      )}
      <Card>
        {tab === 'waitlist' ? <WaitlistTable timezone={timezone} /> : <BookingsTable query={bookings} timezone={timezone} onAction={setAction} />}
      </Card>
      <DecisionModal
        key={action ? `${action.kind}-${action.booking.id}` : 'none'}
        action={action}
        timezone={timezone}
        onClose={() => setAction(null)}
        onDone={() => {
          setAction(null)
          bookings.reload()
        }}
      />
    </>
  )
}
