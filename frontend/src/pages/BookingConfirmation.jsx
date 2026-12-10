import { useState } from 'react'
import { useParams } from 'react-router'
import { bookingsApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { QrModal } from '../components/QrModal.jsx'
import { StatusBadge } from '../components/ui/Badge.jsx'
import { LinkButton } from '../components/ui/Button.jsx'
import { Card, CardBody } from '../components/ui/Card.jsx'
import { Alert, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { fmtRange } from '../lib/format.js'
import { useApi } from '../lib/useApi.js'

export default function BookingConfirmation() {
  const { id } = useParams()
  const { timezone } = useAuth()
  const booking = useApi(() => bookingsApi.get(id), [id])
  const [qrFor, setQrFor] = useState(null)

  if (booking.loading) return <LoadingBlock />
  if (booking.error) return <ErrorState message={booking.error} onRetry={booking.reload} />
  const b = booking.data
  const pending = b.status === 'pending'

  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <CardBody className="space-y-4 py-8 text-center">
          <div className={`mx-auto flex size-12 items-center justify-center rounded-full ${pending ? 'bg-amber-100 text-amber-700' : 'bg-emerald-100 text-emerald-700'}`} aria-hidden="true">
            {pending ? '…' : '✓'}
          </div>
          <h1 className="text-xl font-semibold text-slate-900">{pending ? 'Request sent' : 'Booking confirmed'}</h1>
          <p className="text-slate-600">
            <span className="font-medium text-slate-900">{b.resource.name}</span>
            <br />
            {fmtRange(b.start_at, b.end_at, timezone)}
          </p>
          <StatusBadge status={b.status} />
          {pending && <Alert tone="info">A manager needs to approve this. The slot is held for you meanwhile, and you will get a notification with the decision.</Alert>}
          {!pending && <p className="text-sm text-slate-500">A confirmation is in your notifications. Bring the QR code to check in.</p>}
          <div className="flex flex-wrap justify-center gap-2 pt-2">
            {b.has_qr && <button type="button" onClick={() => setQrFor(b)} className="rounded-lg bg-brand-700 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800">Show QR code</button>}
            <LinkButton to="/bookings" variant="secondary">My bookings</LinkButton>
            <LinkButton to="/resources" variant="ghost">Book something else</LinkButton>
          </div>
        </CardBody>
      </Card>
      <QrModal booking={qrFor} onClose={() => setQrFor(null)} />
    </div>
  )
}
