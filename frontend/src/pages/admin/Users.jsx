import { useState } from 'react'
import { errorMessage } from '../../api/client.js'
import { usersApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { Badge } from '../../components/ui/Badge.jsx'
import { Button } from '../../components/ui/Button.jsx'
import { Card } from '../../components/ui/Card.jsx'
import { Field, Input, Select } from '../../components/ui/Field.jsx'
import { Modal } from '../../components/ui/Modal.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { Alert, EmptyState, ErrorState, LoadingBlock } from '../../components/ui/States.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { useToast } from '../../components/ui/toast-context.js'
import { fmtDateTime } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

const PAGE = 25

function CreateUser({ open, onClose, onCreated }) {
  const [form, setForm] = useState({ full_name: '', email: '', password: '', role: 'manager' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))
  const submit = async () => {
    setError('')
    setBusy(true)
    try {
      await usersApi.create(form)
      setForm({ full_name: '', email: '', password: '', role: 'manager' })
      onCreated()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      open={open}
      title="Add a user"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={submit} loading={busy} disabled={!form.full_name || !form.email || form.password.length < 10}>Create user</Button>
        </>
      }
    >
      <div className="space-y-3">
        {error && <Alert tone="error">{error}</Alert>}
        <Field label="Full name">{(id) => <Input id={id} value={form.full_name} onChange={set('full_name')} />}</Field>
        <Field label="Email">{(id) => <Input id={id} type="email" value={form.email} onChange={set('email')} />}</Field>
        <Field label="Temporary password" hint="At least 10 characters. Ask them to change it after signing in.">
          {(id) => <Input id={id} type="text" autoComplete="off" value={form.password} onChange={set('password')} />}
        </Field>
        <Field label="Role">
          {(id) => (
            <Select id={id} value={form.role} onChange={set('role')}>
              <option value="student">Student</option>
              <option value="manager">Resource manager</option>
              <option value="admin">Administrator</option>
            </Select>
          )}
        </Field>
      </div>
    </Modal>
  )
}

export default function Users() {
  const { user: me, timezone } = useAuth()
  const { notify } = useToast()
  const [filters, setFilters] = useState({ q: '', role: '', is_active: '' })
  const [offset, setOffset] = useState(0)
  const [creating, setCreating] = useState(false)
  const users = useApi(
    () =>
      usersApi.list({
        q: filters.q || undefined,
        role: filters.role || undefined,
        is_active: filters.is_active === '' ? undefined : filters.is_active,
        limit: PAGE,
        offset,
      }),
    [filters.q, filters.role, filters.is_active, offset],
  )

  const update = async (u, changes, message) => {
    try {
      const saved = await usersApi.update(u.id, changes)
      users.setData((d) => ({ ...d, items: d.items.map((x) => (x.id === u.id ? saved : x)) }))
      notify(message)
    } catch (err) {
      notify(errorMessage(err), 'error')
    }
  }
  const setFilter = (key) => (e) => {
    setOffset(0)
    setFilters((f) => ({ ...f, [key]: e.target.value }))
  }

  return (
    <>
      <PageHeader title="Users" description="Everyone in your university. Deactivated users are signed out at once." actions={<Button onClick={() => setCreating(true)}>Add user</Button>} />
      <div className="mb-4 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-3">
        <Field label="Search">{(id) => <Input id={id} type="search" placeholder="Name or email" value={filters.q} onChange={setFilter('q')} />}</Field>
        <Field label="Role">
          {(id) => (
            <Select id={id} value={filters.role} onChange={setFilter('role')}>
              <option value="">Any</option>
              <option value="student">Student</option>
              <option value="manager">Manager</option>
              <option value="admin">Admin</option>
            </Select>
          )}
        </Field>
        <Field label="Status">
          {(id) => (
            <Select id={id} value={filters.is_active} onChange={setFilter('is_active')}>
              <option value="">Any</option>
              <option value="true">Active</option>
              <option value="false">Deactivated</option>
            </Select>
          )}
        </Field>
      </div>
      <Card>
        {users.loading && <LoadingBlock />}
        {users.error && <ErrorState message={users.error} onRetry={users.reload} />}
        {users.data && (
          <Table
            rows={users.data.items}
            empty={<EmptyState title="No users match" />}
            columns={[
              { key: 'name', label: 'Name', render: (u) => <><span className="block font-medium text-slate-900">{u.full_name}</span><span className="text-xs text-slate-500">{u.email}</span></> },
              {
                key: 'role',
                label: 'Role',
                render: (u) => (
                  <Select
                    aria-label={`Role of ${u.full_name}`}
                    value={u.role}
                    disabled={u.id === me.id}
                    className="h-8 w-32"
                    onChange={(e) => update(u, { role: e.target.value }, 'Role updated.')}
                  >
                    <option value="student">Student</option>
                    <option value="manager">Manager</option>
                    <option value="admin">Admin</option>
                  </Select>
                ),
              },
              { key: 'status', label: 'Status', render: (u) => (u.is_active ? <Badge tone="green">Active</Badge> : <Badge>Deactivated</Badge>) },
              { key: 'last', label: 'Last sign-in', render: (u) => (u.last_login_at ? fmtDateTime(u.last_login_at, timezone) : 'Never') },
              {
                key: 'actions',
                label: '',
                className: 'text-right',
                render: (u) =>
                  u.id === me.id ? (
                    <span className="text-xs text-slate-400">You</span>
                  ) : (
                    <Button size="sm" variant={u.is_active ? 'ghost' : 'secondary'} onClick={() => update(u, { is_active: !u.is_active }, u.is_active ? 'User deactivated.' : 'User reactivated.')}>
                      {u.is_active ? 'Deactivate' : 'Reactivate'}
                    </Button>
                  ),
              },
            ]}
          />
        )}
      </Card>
      {users.data && users.data.total > PAGE && (
        <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
          <span>{offset + 1}–{Math.min(offset + PAGE, users.data.total)} of {users.data.total}</span>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</Button>
            <Button variant="secondary" size="sm" disabled={offset + PAGE >= users.data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
          </div>
        </div>
      )}
      <CreateUser
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={() => {
          setCreating(false)
          notify('User created.')
          users.reload()
        }}
      />
    </>
  )
}
