import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../../api/client.js'
import { categoriesApi, resourcesApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { StatusBadge } from '../../components/ui/Badge.jsx'
import { Button, LinkButton } from '../../components/ui/Button.jsx'
import { Card, CardBody, CardHeader } from '../../components/ui/Card.jsx'
import { Input } from '../../components/ui/Field.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { useToast } from '../../components/ui/toast-context.js'
import { useApi } from '../../lib/useApi.js'

function Categories() {
  const { notify } = useToast()
  const list = useApi(() => categoriesApi.list(), [])
  const [name, setName] = useState('')

  const run = async (fn, message) => {
    try {
      await fn()
      notify(message)
      list.reload()
    } catch (err) {
      notify(errorMessage(err), 'error')
    }
  }

  return (
    <Card>
      <CardHeader title="Categories" />
      <CardBody>
        <form
          className="mb-4 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            run(() => categoriesApi.create({ name: name.trim() }), 'Category added.').then(() => setName(''))
          }}
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="New category" aria-label="New category name" maxLength={100} />
          <Button type="submit" disabled={!name.trim()}>Add</Button>
        </form>
        {list.loading && <LoadingBlock />}
        <ul className="divide-y divide-slate-100">
          {(list.data ?? []).map((c) => (
            <li key={c.id} className="flex items-center justify-between py-2 text-sm">
              <span>{c.name}</span>
              <span className="flex gap-1">
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    const next = window.prompt('Rename category', c.name)
                    if (next && next.trim() && next !== c.name) run(() => categoriesApi.update(c.id, { name: next.trim() }), 'Category renamed.')
                  }}
                >
                  Rename
                </Button>
                <Button size="sm" variant="ghost" onClick={() => run(() => categoriesApi.remove(c.id), 'Category deleted.')}>Delete</Button>
              </span>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  )
}

export default function ManageResources() {
  const { can } = useAuth()
  const admin = can('resources:write')
  const resources = useApi(() => resourcesApi.list({ managed: !admin, limit: 100 }), [admin])

  return (
    <>
      <PageHeader
        title="Resources"
        description={admin ? 'Every resource in your university.' : 'Resources assigned to you. Set their hours and block times.'}
        actions={admin ? <LinkButton to="/manage/resources/new">New resource</LinkButton> : null}
      />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          {resources.loading && <LoadingBlock />}
          {resources.error && <ErrorState message={resources.error} onRetry={resources.reload} />}
          {resources.data && (
            <Table
              rows={resources.data.items}
              empty={<EmptyState title={admin ? 'No resources yet' : 'No resources assigned to you'} description={admin ? 'Create categories, then add resources.' : 'Ask an administrator to assign you.'} />}
              columns={[
                { key: 'name', label: 'Name', render: (r) => <Link to={`/manage/resources/${r.id}`} className="font-medium text-brand-700 hover:underline">{r.name}</Link> },
                { key: 'category', label: 'Category', render: (r) => r.category.name },
                { key: 'capacity', label: 'Capacity' },
                { key: 'managers', label: 'Managers', render: (r) => r.managers.map((m) => m.full_name).join(', ') || '–' },
                { key: 'status', label: 'Status', render: (r) => <StatusBadge status={r.status} /> },
              ]}
            />
          )}
        </Card>
        {admin && <Categories />}
      </div>
    </>
  )
}
