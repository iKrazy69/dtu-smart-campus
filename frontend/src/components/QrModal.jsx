import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client.js'
import { bookingsApi } from '../api/index.js'
import { Modal } from './ui/Modal.jsx'
import { Alert, LoadingBlock } from './ui/States.jsx'

// The SVG is shown through <img src="data:...">, never injected as HTML.
function QrImage({ booking }) {
  const [state, setState] = useState({ src: null, error: '' })

  useEffect(() => {
    let cancelled = false
    bookingsApi.qrSvg(booking.id).then(
      (svg) => !cancelled && setState({ src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`, error: '' }),
      (err) => !cancelled && setState({ src: null, error: errorMessage(err) }),
    )
    return () => {
      cancelled = true
    }
  }, [booking.id])

  if (state.error) return <Alert tone="error">{state.error}</Alert>
  if (!state.src) return <LoadingBlock label="Making your QR code…" />
  return (
    <div className="text-center">
      <img src={state.src} alt={`QR code for ${booking.resource.name}`} className="mx-auto size-64" />
      <p className="mt-3 text-sm text-slate-600">
        Show this to the resource manager when you arrive. It works from shortly before your booking starts until it ends.
      </p>
    </div>
  )
}

export function QrModal({ booking, onClose }) {
  return (
    <Modal open={Boolean(booking)} title="Check-in QR code" onClose={onClose}>
      {booking && <QrImage key={booking.id} booking={booking} />}
    </Modal>
  )
}
