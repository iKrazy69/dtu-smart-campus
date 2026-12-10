import { useState } from 'react'
import { auditApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { Button } from '../../components/ui/Button.jsx'
import { Card } from '../../components/ui/Card.jsx'
import { Field, Input } from '../../components/ui/Field.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { fmtDateTime } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

const PAGE = 50

export default function AuditLog() {
  const { timezone } = useAuth()
  const [action, setAction] = useState('')
  const [entityType, setEntityType] = useState('')
  const [offset, setOffset] = useState(0)
  const logs = useApi(
    () => auditApi.list({ action: action || undefined, entity_type: entityType || undefined, limit: PAGE, offset }),
    [action, entityType, offset],
  )

  return (
    <>
      <PageHeader title="Audit log" description="Who changed what, and when. Entries are saved together with the change itself." />
      <div className="mb-4 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2">
        <Field label="Action" hint="e.g. booking.created, user.updated, auth.login_failed">
          {(id) => <Input id={id} value={action} onChange={(e) => { setOffset(0); setAction(e.target.value.trim()) }} />}
        </Field>
        <Field label="Object type" hint="e.g. booking, user, resource">
          {(id) => <Input id={id} value={entityType} onChange={(e) => { setOffset(0); setEntityType(e.target.value.trim()) }} />}
        </Field>
      </div>
      <Card>
        {logs.loading && <LoadingBlock />}
        {logs.error && <ErrorState message={logs.error} onRetry={logs.reload} />}
        {logs.data && (
          <Table
            rows={logs.data.items}
            empty={<EmptyState title="No entries" />}
            columns={[
              { key: 'time', label: 'Time', render: (l) => <span className="whitespace-nowrap">{fmtDateTime(l.created_at, timezone)}</span> },
              { key: 'actor', label: 'Who', render: (l) => l.actor?.full_name ?? <span className="text-slate-400">System</span> },
              { key: 'action', label: 'Action', render: (l) => <code className="text-xs">{l.action}</code> },
              { key: 'entity', label: 'Object', render: (l) => <span className="text-xs">{l.entity_type}{l.entity_id ? ` · ${l.entity_id.slice(0, 8)}` : ''}</span> },
              { key: 'details', label: 'Details', render: (l) => (Object.keys(l.details).length ? <pre className="max-w-sm overflow-x-auto whitespace-pre-wrap text-xs text-slate-600">{JSON.stringify(l.details, null, 1)}</pre> : '–') },
              { key: 'ip', label: 'IP', render: (l) => <span className="text-xs">{l.ip_address ?? '–'}</span> },
            ]}
          />
        )}
      </Card>
      {logs.data && logs.data.total > PAGE && (
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Newer</Button>
          <Button variant="secondary" size="sm" disabled={offset + PAGE >= logs.data.total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
        </div>
      )}
    </>
  )
}
