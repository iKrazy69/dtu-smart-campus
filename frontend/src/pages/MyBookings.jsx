import { useState } from 'react'
import { errorMessage } from '../api/client.js'
import { bookingsApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { BookingCard } from '../components/BookingCard.jsx'
import { QrModal } from '../components/QrModal.jsx'
import { Button, LinkButton } from '../components/ui/Button.jsx'
import { Card } from '../components/ui/Card.jsx'
import { Field, Input } from '../components/ui/Field.jsx'
import { Modal } from '../components/ui/Modal.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { Tabs } from '../components/ui/Tabs.jsx'
import { useToast } from '../components/ui/toast-context.js'
import { fmtRange } from '../lib/format.js'
import { useApi } from '../lib/useApi.js'

const PAGE = 20

export default function MyBookings() {
  const { timezone } = useAuth()
  const { notify } = useToast()
  const [scope, setScope] = useState('upcoming')
  const [offset, setOffset] = useState(0)
  const [qrFor, setQrFor] = useState(null)
  const [cancelling, setCancelling] = useState(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const bookings = useApi(() => bookingsApi.mine({ scope, limit: PAGE, offset }), [scope, offset])

  const confirmCancel = async () => {
    setBusy(true)
    try {
      await bookingsApi.cancel(cancelling.id, reason)
      notify('Booking cancelled.')
      setCancelling(null)
      setReason('')
      bookings.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }

  const data = bookings.data
  return (
    <>
      <PageHeader title="My bookings" actions={<LinkButton to="/resources">New booking</LinkButton>} />
      <Tabs
        value={scope}
        onChange={(v) => {
          setScope(v)
          setOffset(0)
        }}
        tabs={[
          { value: 'upcoming', label: 'Upcoming' },
          { value: 'past', label: 'Past and cancelled' },
        ]}
      />
      <Card>
        {bookings.loading && <LoadingBlock />}
        {bookings.error && <ErrorState message={bookings.error} onRetry={bookings.reload} />}
        {data && data.items.length === 0 && (
          <EmptyState
            title={scope === 'upcoming' ? 'No upcoming bookings' : 'Nothing here yet'}
            action={scope === 'upcoming' ? <LinkButton to="/resources">Find a resource</LinkButton> : null}
          />
        )}
        {data && data.items.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {data.items.map((b) => (
              <BookingCard key={b.id} booking={b} timezone={timezone} onCancel={setCancelling} onShowQr={setQrFor} />
            ))}
          </ul>
        )}
      </Card>
      {data && data.total > PAGE && (
        <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
          <span>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</Button>
            <Button variant="secondary" size="sm" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
          </div>
        </div>
      )}
      <QrModal booking={qrFor} onClose={() => setQrFor(null)} />
      <Modal
        open={Boolean(cancelling)}
        title="Cancel this booking?"
        onClose={() => setCancelling(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelling(null)}>Keep it</Button>
            <Button variant="danger" loading={busy} onClick={confirmCancel}>Cancel booking</Button>
          </>
        }
      >
        {cancelling && (
          <div className="space-y-3">
            <p className="text-sm text-slate-600">
              {cancelling.resource.name}, {fmtRange(cancelling.start_at, cancelling.end_at, timezone)}. The slot will go to the next person on the waitlist.
            </p>
            <Field label="Reason (optional)">
              {(id) => <Input id={id} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />}
            </Field>
          </div>
        )}
      </Modal>
    </>
  )
}
