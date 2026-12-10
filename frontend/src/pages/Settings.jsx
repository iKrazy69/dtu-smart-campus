import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { errorMessage } from '../api/client.js'
import { policiesApi, usersApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { Button } from '../components/ui/Button.jsx'
import { Card, CardBody, CardHeader } from '../components/ui/Card.jsx'
import { Field, Input, Select } from '../components/ui/Field.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { Alert, LoadingBlock } from '../components/ui/States.jsx'
import { useToast } from '../components/ui/toast-context.js'

const POLICY_FIELDS = [
  ['min_duration_minutes', 'Shortest booking (minutes)'],
  ['max_duration_minutes', 'Longest booking (minutes)'],
  ['advance_booking_days', 'Book up to (days ahead)'],
  ['cancellation_deadline_hours', 'Cancel up to (hours before)'],
  ['buffer_minutes', 'Gap between bookings (minutes)'],
  ['max_active_bookings_per_user', 'Upcoming bookings per user'],
  ['waitlist_offer_minutes', 'Waitlist offer lasts (minutes)'],
  ['checkin_opens_minutes_before', 'Check-in opens (minutes before)'],
  ['checkin_grace_minutes', 'No-show after (minutes late)'],
  ['reminder_minutes_before', 'Reminder (minutes before)'],
]

function ProfileCard() {
  const { user, reloadUser } = useAuth()
  const { notify } = useToast()
  const [name, setName] = useState(user.full_name)
  const [busy, setBusy] = useState(false)
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      await usersApi.updateMe({ full_name: name })
      await reloadUser()
      notify('Profile saved.')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader title="Profile" description={`${user.email} · ${user.role} · ${user.tenant.name}`} />
      <CardBody>
        <form onSubmit={save} className="flex flex-wrap items-end gap-3">
          <Field label="Full name" className="min-w-64 flex-1">
            {(id) => <Input id={id} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Button type="submit" loading={busy} disabled={!name.trim() || name === user.full_name}>Save</Button>
        </form>
      </CardBody>
    </Card>
  )
}

function PasswordCard() {
  const { logout } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ current_password: '', new_password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await usersApi.changePassword(form)
      await logout()
      navigate('/login', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader title="Password" description="Changing it signs you out everywhere, including here." />
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          {error && <div className="sm:col-span-2"><Alert tone="error">{error}</Alert></div>}
          <Field label="Current password">
            {(id) => <Input id={id} type="password" autoComplete="current-password" value={form.current_password} onChange={(e) => setForm((f) => ({ ...f, current_password: e.target.value }))} />}
          </Field>
          <Field label="New password" hint="At least 10 characters.">
            {(id) => <Input id={id} type="password" autoComplete="new-password" value={form.new_password} onChange={(e) => setForm((f) => ({ ...f, new_password: e.target.value }))} />}
          </Field>
          <div className="sm:col-span-2">
            <Button type="submit" loading={busy} disabled={!form.current_password || form.new_password.length < 10}>Change password</Button>
          </div>
        </form>
      </CardBody>
    </Card>
  )
}

function PolicyCard() {
  const { notify } = useToast()
  const [policy, setPolicy] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    policiesApi.get().then(setPolicy).catch((err) => setError(errorMessage(err)))
  }, [])
  const save = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const body = Object.fromEntries(POLICY_FIELDS.map(([key]) => [key, Number(policy[key])]))
      body.slot_minutes = Number(policy.slot_minutes)
      setPolicy(await policiesApi.update(body))
      notify('Booking rules saved.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader title="Booking rules" description="Defaults for the whole university. A resource can override some of them." />
      <CardBody>
        {!policy && !error && <LoadingBlock />}
        {error && <Alert tone="error">{error}</Alert>}
        {policy && (
          <form onSubmit={save} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {POLICY_FIELDS.map(([key, label]) => (
              <Field key={key} label={label}>
                {(id) => <Input id={id} type="number" min={0} value={policy[key]} onChange={(e) => setPolicy((p) => ({ ...p, [key]: e.target.value }))} />}
              </Field>
            ))}
            <Field label="Slot size (minutes)">
              {(id) => (
                <Select id={id} value={policy.slot_minutes} onChange={(e) => setPolicy((p) => ({ ...p, slot_minutes: e.target.value }))}>
                  {[5, 10, 15, 20, 30, 60].map((m) => <option key={m} value={m}>{m}</option>)}
                </Select>
              )}
            </Field>
            <div className="sm:col-span-2 lg:col-span-3">
              <Button type="submit" loading={busy}>Save rules</Button>
            </div>
          </form>
        )}
      </CardBody>
    </Card>
  )
}

export default function Settings() {
  const { can } = useAuth()
  return (
    <>
      <PageHeader title="Settings" />
      <div className="space-y-6">
        <ProfileCard />
        <PasswordCard />
        {can('policies:manage') && <PolicyCard />}
      </div>
    </>
  )
}
