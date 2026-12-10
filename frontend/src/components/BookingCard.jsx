import { Link } from 'react-router'
import { fmtRange } from '../lib/format.js'
import { StatusBadge } from './ui/Badge.jsx'
import { Button } from './ui/Button.jsx'

export function BookingCard({ booking, timezone, onCancel, onShowQr, busy }) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-4 px-5 py-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <Link to={`/resources/${booking.resource.id}`} className="font-medium text-slate-900 hover:underline">
            {booking.resource.name}
          </Link>
          <StatusBadge status={booking.status} />
          {booking.checked_in_at && <span className="text-xs text-emerald-700">Checked in</span>}
        </div>
        <p className="mt-1 text-sm text-slate-600">{fmtRange(booking.start_at, booking.end_at, timezone)}</p>
        <p className="mt-0.5 truncate text-sm text-slate-500">{booking.purpose}</p>
        {booking.decision_note && <p className="mt-1 text-xs text-slate-500">Note: {booking.decision_note}</p>}
        {booking.cancellation_reason && <p className="mt-1 text-xs text-slate-500">Reason: {booking.cancellation_reason}</p>}
      </div>
      <div className="flex gap-2">
        {booking.has_qr && onShowQr && (
          <Button variant="secondary" size="sm" onClick={() => onShowQr(booking)}>
            Show QR
          </Button>
        )}
        {booking.can_cancel && onCancel && (
          <Button variant="ghost" size="sm" onClick={() => onCancel(booking)} loading={busy}>
            Cancel
          </Button>
        )}
      </div>
    </li>
  )
}
