import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { errorMessage } from '../api/client.js'
import { useAuth } from '../auth/context.js'
import { Button } from '../components/ui/Button.jsx'
import { Field, Input, Select } from '../components/ui/Field.jsx'
import { Alert } from '../components/ui/States.jsx'
import { AuthCard } from '../components/AuthCard.jsx'
import { useTenants } from '../lib/useTenants.js'

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const tenants = useTenants()
  const [form, setForm] = useState({ tenant_slug: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const tenantSlug = form.tenant_slug || tenants[0]?.slug || ''
  const update = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }))

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await login({ ...form, tenant_slug: tenantSlug })
      const from = location.state?.from
      navigate(from ? `${from.pathname}${from.search ?? ''}` : '/dashboard', { replace: true })
    } catch (err) {
      setError(errorMessage(err, 'Could not sign in.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="Sign in" subtitle="Use the account your university gave you, or the one you created.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Alert tone="error">{error}</Alert>}
        <Field label="University">
          {(id) => (
            <Select id={id} value={tenantSlug} onChange={update('tenant_slug')} required>
              {tenants.map((t) => (
                <option key={t.slug} value={t.slug}>{t.name}</option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Email">
          {(id) => <Input id={id} type="email" autoComplete="email" value={form.email} onChange={update('email')} required />}
        </Field>
        <Field label="Password">
          {(id) => <Input id={id} type="password" autoComplete="current-password" value={form.password} onChange={update('password')} required />}
        </Field>
        <Button type="submit" className="w-full" loading={busy} disabled={!form.email || !form.password || !tenantSlug}>
          Sign in
        </Button>
        <p className="text-center text-sm text-slate-500">
          New here? <Link to="/register" className="font-medium text-brand-700 hover:underline">Create a student account</Link>
        </p>
      </form>
    </AuthCard>
  )
}
