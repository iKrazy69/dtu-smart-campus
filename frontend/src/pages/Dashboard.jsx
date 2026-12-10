import { useState } from 'react'
import { Link } from 'react-router'
import { analyticsApi, bookingsApi, waitlistApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { StatusBadge } from '../components/ui/Badge.jsx'
import { LinkButton } from '../components/ui/Button.jsx'
import { Card, CardHeader } from '../components/ui/Card.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { StatCard } from '../components/ui/StatCard.jsx'
import { fmtRange, fmtTime, isoDateInZone, zonedLocalToIso, addDays } from '../lib/format.js'
import { useApi } from '../lib/useApi.js'

function BookingList({ title, description, query, empty, timezone, showUser = false, action }) {
  return (
    <Card>
      <CardHeader title={title} description={description} actions={action} />
      {query.loading && <LoadingBlock />}
      {query.error && <ErrorState message={query.error} onRetry={query.reload} />}
      {query.data && query.data.items.length === 0 && empty}
      {query.data && query.data.items.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {query.data.items.map((b) => (
            <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
              <div>
                <p className="text-sm font-medium text-slate-900">{b.resource.name}</p>
                <p className="text-sm text-slate-500">
                  {fmtRange(b.start_at, b.end_at, timezone)}
                  {showUser && ` · ${b.user.full_name}`}
                </p>
              </div>
              <StatusBadge status={b.status} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function StudentHome({ timezone }) {
  const upcoming = useApi(() => bookingsApi.mine({ scope: 'upcoming', limit: 5 }), [])
  const waitlist = useApi(() => waitlistApi.mine(), [])
  const offers = (waitlist.data ?? []).filter((e) => e.status === 'offered')
  return (
    <div className="space-y-6">
      {offers.length > 0 && (
        <div className="rounded-xl border border-brand-200 bg-brand-50 px-5 py-4">
          <p className="font-medium text-brand-900">A slot you waited for is free: {offers[0].resource.name}, {fmtRange(offers[0].start_at, offers[0].end_at, timezone)}.</p>
          <p className="mt-1 text-sm text-brand-800">The offer expires at {fmtTime(offers[0].offer_expires_at, timezone)}.</p>
          <LinkButton to="/waitlist" size="sm" className="mt-3">Open waitlist</LinkButton>
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Upcoming bookings" value={upcoming.data?.total ?? '–'} />
        <StatCard label="Waiting for" value={(waitlist.data ?? []).filter((e) => e.status === 'waiting').length} hint="slots on the waitlist" />
        <StatCard label="Open offers" value={offers.length} />
      </div>
      <BookingList
        title="Your next bookings"
        query={upcoming}
        timezone={timezone}
        action={<LinkButton to="/bookings" variant="secondary" size="sm">All bookings</LinkButton>}
        empty={<EmptyState title="Nothing booked yet" action={<LinkButton to="/resources">Find a resource</LinkButton>} />}
      />
    </div>
  )
}

function StaffHome({ timezone, isAdmin }) {
  const [today] = useState(() => isoDateInZone(new Date(), timezone))
  const pending = useApi(() => bookingsApi.list({ status: 'pending', limit: 5 }), [])
  const todays = useApi(
    () =>
      bookingsApi.list({
        start: zonedLocalToIso(`${today}T00:00`, timezone),
        end: zonedLocalToIso(`${addDays(today, 1)}T00:00`, timezone),
        limit: 8,
      }),
    [today, timezone],
  )
  const stats = useApi(() => analyticsApi.dashboard({}), [])
  const s = stats.data
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Pending approvals" value={s?.pending_approvals ?? '–'} />
        <StatCard label="Bookings, last 30 days" value={s?.total_bookings ?? '–'} />
        <StatCard label="Utilisation" value={s ? `${s.utilisation_percent}%` : '–'} hint="booked time ÷ opening hours" />
        <StatCard label="No-show rate" value={s ? `${s.no_show_rate_percent}%` : '–'} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <BookingList
          title="Waiting for your approval"
          query={pending}
          timezone={timezone}
          showUser
          action={<LinkButton to="/manage/bookings" variant="secondary" size="sm">Review</LinkButton>}
          empty={<EmptyState title="No pending requests" />}
        />
        <BookingList
          title="Today"
          description={isAdmin ? 'All resources' : 'Your resources'}
          query={todays}
          timezone={timezone}
          showUser
          action={<LinkButton to="/manage/checkin" variant="secondary" size="sm">Check-in</LinkButton>}
          empty={<EmptyState title="No bookings today" />}
        />
      </div>
      <p className="text-sm text-slate-500">
        More numbers on the <Link to="/analytics" className="font-medium text-brand-700 hover:underline">analytics page</Link>.
      </p>
    </div>
  )
}

export default function Dashboard() {
  const { user, timezone, can } = useAuth()
  const staff = can('bookings:review')
  return (
    <>
      <PageHeader
        title={`Hello, ${user.full_name.split(' ')[0]}`}
        description={staff ? 'Here is what needs your attention.' : 'Find a space, book it, and check in with your QR code.'}
        actions={<LinkButton to="/resources">Book a resource</LinkButton>}
      />
      {staff ? <StaffHome timezone={timezone} isAdmin={user.role === 'admin'} /> : <StudentHome timezone={timezone} />}
    </>
  )
}
