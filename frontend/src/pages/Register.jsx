import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { errorMessage } from '../api/client.js'
import { authApi } from '../api/index.js'
import { useAuth } from '../auth/context.js'
import { Button } from '../components/ui/Button.jsx'
import { Field, Input, Select } from '../components/ui/Field.jsx'
import { Alert } from '../components/ui/States.jsx'
import { AuthCard } from '../components/AuthCard.jsx'
import { useTenants } from '../lib/useTenants.js'

export default function Register() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const tenants = useTenants()
  const [form, setForm] = useState({ tenant_slug: '', full_name: '', email: '', password: '', confirm: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const tenantSlug = form.tenant_slug || tenants[0]?.slug || ''
  const update = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }))
  const mismatch = form.confirm && form.password !== form.confirm
  const tooShort = form.password && form.password.length < 10

  const submit = async (event) => {
    event.preventDefault()
    if (mismatch || tooShort) return
    setError('')
    setBusy(true)
    try {
      const { confirm: _confirm, ...rest } = form
      const body = { ...rest, tenant_slug: tenantSlug }
      await authApi.register(body)
      await login({ tenant_slug: body.tenant_slug, email: body.email, password: body.password })
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setError(errorMessage(err, 'Could not create the account.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="Create a student account" subtitle="Managers and administrators are added by an administrator.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Alert tone="error">{error}</Alert>}
        <Field label="University">
          {(id) => (
            <Select id={id} value={tenantSlug} onChange={update('tenant_slug')}>
              {tenants.map((t) => (
                <option key={t.slug} value={t.slug}>{t.name}</option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Full name">
          {(id) => <Input id={id} autoComplete="name" value={form.full_name} onChange={update('full_name')} maxLength={200} required />}
        </Field>
        <Field label="Email">
          {(id) => <Input id={id} type="email" autoComplete="email" value={form.email} onChange={update('email')} required />}
        </Field>
        <Field label="Password" hint="At least 10 characters." error={tooShort ? 'Use at least 10 characters.' : ''}>
          {(id) => <Input id={id} type="password" autoComplete="new-password" value={form.password} onChange={update('password')} maxLength={128} required />}
        </Field>
        <Field label="Confirm password" error={mismatch ? 'Passwords do not match.' : ''}>
          {(id) => <Input id={id} type="password" autoComplete="new-password" value={form.confirm} onChange={update('confirm')} required />}
        </Field>
        <Button type="submit" className="w-full" loading={busy} disabled={!form.full_name || !form.email || !form.password || mismatch || tooShort}>
          Create account
        </Button>
        <p className="text-center text-sm text-slate-500">
          Already have an account? <Link to="/login" className="font-medium text-brand-700 hover:underline">Sign in</Link>
        </p>
      </form>
    </AuthCard>
  )
}
