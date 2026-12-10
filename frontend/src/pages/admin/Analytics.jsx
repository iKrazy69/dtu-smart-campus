import { useState } from 'react'
import { analyticsApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { BarChart, MeterBar } from '../../components/ui/BarChart.jsx'
import { Card, CardBody, CardHeader } from '../../components/ui/Card.jsx'
import { Field, Input } from '../../components/ui/Field.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { StatCard } from '../../components/ui/StatCard.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { addDays, isoDateInZone, zonedLocalToIso } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

export default function Analytics() {
  const { timezone, user } = useAuth()
  const [range, setRange] = useState(() => {
    const today = isoDateInZone(new Date(), timezone)
    return { from: addDays(today, -29), to: today }
  })
  const valid = range.from && range.to && range.from <= range.to
  const stats = useApi(
    () =>
      valid
        ? analyticsApi.dashboard({
            from: zonedLocalToIso(`${range.from}T00:00`, timezone),
            to: zonedLocalToIso(`${addDays(range.to, 1)}T00:00`, timezone),
          })
        : Promise.resolve(null),
    [range.from, range.to, timezone],
  )
  const s = stats.data

  return (
    <>
      <PageHeader
        title="Analytics"
        description={user.role === 'admin' ? 'All resources in your university.' : 'Resources you manage.'}
        actions={
          <div className="flex items-end gap-2">
            <Field label="From">{(id) => <Input id={id} type="date" value={range.from} max={range.to} onChange={(e) => setRange((r) => ({ ...r, from: e.target.value }))} />}</Field>
            <Field label="To">{(id) => <Input id={id} type="date" value={range.to} min={range.from} onChange={(e) => setRange((r) => ({ ...r, to: e.target.value }))} />}</Field>
          </div>
        }
      />
      {stats.loading && <LoadingBlock />}
      {stats.error && <ErrorState message={stats.error} onRetry={stats.reload} />}
      {s && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Bookings" value={s.total_bookings} hint={`${s.by_status.confirmed} confirmed · ${s.by_status.completed} completed`} />
            <StatCard label="Utilisation" value={`${s.utilisation_percent}%`} hint="booked time ÷ opening hours" />
            <StatCard label="Cancellation rate" value={`${s.cancellation_rate_percent}%`} hint={`${s.by_status.cancelled} cancelled`} />
            <StatCard label="No-show rate" value={`${s.no_show_rate_percent}%`} hint="of bookings whose time has passed" />
            <StatCard label="Pending approvals" value={s.pending_approvals} />
            <StatCard label="Resources" value={s.total_resources} hint={`${s.active_resources} active`} />
            <StatCard label="Rejected" value={s.by_status.rejected} />
            <StatCard label="No-shows" value={s.by_status.no_show} />
          </div>
          {s.total_bookings === 0 ? (
            <Card><EmptyState title="No bookings in this period" /></Card>
          ) : (
            <>
              <div className="grid gap-6 lg:grid-cols-2">
                <Card>
                  <CardHeader title="Peak hours" description={`Bookings by start hour (${s.timezone})`} />
                  <CardBody>
                    <BarChart label="Bookings by start hour" data={s.peak_hours.map((h) => ({ label: `${String(h.hour).padStart(2, '0')}:00`, short: String(h.hour), value: h.bookings }))} />
                  </CardBody>
                </Card>
                <Card>
                  <CardHeader title="Daily bookings" />
                  <CardBody>
                    <BarChart label="Bookings per day" data={s.daily.map((d) => ({ label: d.date, short: d.date.slice(8), value: d.bookings }))} />
                  </CardBody>
                </Card>
              </div>
              <Card>
                <CardHeader title="Resources" description="Most booked first" />
                <Table
                  rowKey="resource_id"
                  rows={s.resources}
                  columns={[
                    { key: 'name', label: 'Resource' },
                    { key: 'bookings', label: 'Bookings', className: 'tabular-nums' },
                    { key: 'booked_hours', label: 'Booked hours', className: 'tabular-nums' },
                    { key: 'utilisation', label: 'Utilisation', render: (r) => <MeterBar percent={r.utilisation_percent} /> },
                  ]}
                />
              </Card>
              <Card>
                <CardHeader title="Weekly trend" />
                <CardBody>
                  <BarChart label="Bookings per week" height={120} data={s.weekly.map((w) => ({ label: `Week of ${w.week_start}`, short: w.week_start.slice(5), value: w.bookings }))} />
                </CardBody>
              </Card>
            </>
          )}
          <p className="text-xs text-slate-500">Figures come from the bookings in the database{s.cached ? ' (cached for up to a minute)' : ''}.</p>
        </div>
      )}
    </>
  )
}
