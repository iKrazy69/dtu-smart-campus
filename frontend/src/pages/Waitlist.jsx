import { useState } from 'react'
import { useNavigate } from 'react-router'
import { errorMessage } from '../api/client.js'
import { waitlistApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { StatusBadge } from '../components/ui/Badge.jsx'
import { Button, LinkButton } from '../components/ui/Button.jsx'
import { Card, CardHeader } from '../components/ui/Card.jsx'
import { Checkbox } from '../components/ui/Field.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { useToast } from '../components/ui/toast-context.js'
import { fmtRange, fmtTime } from '../lib/format.js'
import { useApi } from '../lib/useApi.js'

export default function Waitlist() {
  const { timezone } = useAuth()
  const { notify } = useToast()
  const navigate = useNavigate()
  const [showClosed, setShowClosed] = useState(false)
  const [busyId, setBusyId] = useState(null)
  const entries = useApi(() => waitlistApi.mine({ include_closed: showClosed }), [showClosed])

  const act = async (entry, action) => {
    setBusyId(entry.id)
    try {
      if (action === 'accept') {
        const booking = await waitlistApi.accept(entry.id)
        navigate(`/bookings/${booking.id}/confirmation`)
        return
      }
      if (action === 'decline') await waitlistApi.decline(entry.id)
      if (action === 'leave') await waitlistApi.leave(entry.id)
      notify(action === 'decline' ? 'Offer declined.' : 'You left the waitlist.')
      entries.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
      entries.reload()
    } finally {
      setBusyId(null)
    }
  }

  const list = entries.data ?? []
  const offers = list.filter((e) => e.status === 'offered')
  const rest = list.filter((e) => e.status !== 'offered')

  return (
    <>
      <PageHeader
        title="Waitlist"
        description="When a taken slot frees up, the first person waiting gets an offer for a limited time."
        actions={<Checkbox label="Show closed entries" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} />}
      />
      {entries.loading && <LoadingBlock />}
      {entries.error && <ErrorState message={entries.error} onRetry={entries.reload} />}
      {entries.data && list.length === 0 && (
        <Card>
          <EmptyState
            title="You are not waiting for anything"
            description="On a resource's calendar, select a taken slot and choose Join waitlist."
            action={<LinkButton to="/resources">Browse resources</LinkButton>}
          />
        </Card>
      )}
      {offers.length > 0 && (
        <Card className="mb-6 border-brand-200">
          <CardHeader title="Offers waiting for you" description="Accept before the offer expires, or it goes to the next person." />
          <ul className="divide-y divide-slate-100">
            {offers.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                <div>
                  <p className="font-medium text-slate-900">{e.resource.name}</p>
                  <p className="text-sm text-slate-600">{fmtRange(e.start_at, e.end_at, timezone)}</p>
                  <p className="text-xs font-medium text-amber-700">Expires at {fmtTime(e.offer_expires_at, timezone)}</p>
                </div>
                <div className="flex gap-2">
                  <Button onClick={() => act(e, 'accept')} loading={busyId === e.id}>Accept</Button>
                  <Button variant="secondary" onClick={() => act(e, 'decline')} disabled={busyId === e.id}>Decline</Button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {rest.length > 0 && (
        <Card>
          <ul className="divide-y divide-slate-100">
            {rest.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                <div>
                  <div className="flex items-center gap-2">
                    <p className="font-medium text-slate-900">{e.resource.name}</p>
                    <StatusBadge status={e.status} />
                  </div>
                  <p className="text-sm text-slate-600">{fmtRange(e.start_at, e.end_at, timezone)}</p>
                  {e.position && <p className="text-xs text-slate-500">Position in queue: {e.position}</p>}
                </div>
                {e.status === 'waiting' && (
                  <Button variant="ghost" size="sm" onClick={() => act(e, 'leave')} loading={busyId === e.id}>Leave waitlist</Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  )
}
