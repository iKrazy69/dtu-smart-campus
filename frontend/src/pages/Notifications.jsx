import { useState } from 'react'
import { Link } from 'react-router'
import { notificationsApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { Button } from '../components/ui/Button.jsx'
import { Card } from '../components/ui/Card.jsx'
import { Checkbox } from '../components/ui/Field.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { fmtDateTime } from '../lib/format.js'
import { useApi } from '../lib/useApi.js'

export default function Notifications() {
  const { timezone } = useAuth()
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [limit, setLimit] = useState(20)
  const list = useApi(() => notificationsApi.list({ unread_only: unreadOnly, limit }), [unreadOnly, limit])

  const markAll = async () => {
    await notificationsApi.readAll()
    list.reload()
  }
  const markOne = async (n) => {
    if (n.read_at) return
    const updated = await notificationsApi.read(n.id)
    list.setData((d) => ({ ...d, items: d.items.map((x) => (x.id === n.id ? updated : x)) }))
  }

  return (
    <>
      <PageHeader
        title="Notifications"
        actions={
          <>
            <Checkbox label="Unread only" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
            <Button variant="secondary" size="sm" onClick={markAll}>Mark all as read</Button>
          </>
        }
      />
      <Card>
        {list.loading && <LoadingBlock />}
        {list.error && <ErrorState message={list.error} onRetry={list.reload} />}
        {list.data && list.data.items.length === 0 && <EmptyState title="No notifications" description="Booking updates and waitlist offers will appear here." />}
        {list.data && list.data.items.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {list.data.items.map((n) => (
              <li key={n.id} className={`px-5 py-4 ${n.read_at ? '' : 'bg-brand-50/50'}`} onMouseEnter={() => markOne(n)} onFocus={() => markOne(n)}>
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className={`text-sm ${n.read_at ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>{n.title}</p>
                    <p className="mt-0.5 text-sm text-slate-600">{n.body}</p>
                    {n.type === 'waitlist_offer' && <Link to="/waitlist" className="mt-1 inline-block text-sm font-medium text-brand-700 hover:underline">Open waitlist</Link>}
                    {n.type === 'approval_needed' && <Link to="/manage/bookings" className="mt-1 inline-block text-sm font-medium text-brand-700 hover:underline">Review requests</Link>}
                  </div>
                  <time className="shrink-0 text-xs text-slate-400" dateTime={n.created_at}>{fmtDateTime(n.created_at, timezone)}</time>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {list.data && list.data.total > limit && (
        <div className="mt-4 text-center">
          <Button variant="secondary" onClick={() => setLimit(limit + 20)}>Show more</Button>
        </div>
      )}
    </>
  )
}
