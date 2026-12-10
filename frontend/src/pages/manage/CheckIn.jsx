import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { errorMessage } from '../../api/client.js'
import { checkinApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { Button } from '../../components/ui/Button.jsx'
import { Card, CardBody, CardHeader } from '../../components/ui/Card.jsx'
import { Field, Input } from '../../components/ui/Field.jsx'
import { PageHeader } from '../../components/ui/PageHeader.jsx'
import { Alert, EmptyState, LoadingBlock } from '../../components/ui/States.jsx'
import { Table } from '../../components/ui/Table.jsx'
import { fmtRange, fmtTime } from '../../lib/format.js'
import { useApi } from '../../lib/useApi.js'

// Scanning a student's QR code with a phone camera opens this page with ?token=...
export default function CheckIn() {
  const { timezone } = useAuth()
  const [params, setParams] = useSearchParams()
  const [token, setToken] = useState(params.get('token') ?? '')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const recent = useApi(() => checkinApi.list({ limit: 20 }), [])
  const autoTried = useRef(false)

  const verify = async (value) => {
    setBusy(true)
    setResult(null)
    try {
      const checkin = await checkinApi.verify(value.trim())
      setResult({ ok: true, checkin })
      recent.reload()
    } catch (err) {
      setResult({ ok: false, message: errorMessage(err) })
    } finally {
      setBusy(false)
      if (params.get('token')) setParams({}, { replace: true })
    }
  }

  useEffect(() => {
    const fromUrl = params.get('token')
    if (fromUrl && !autoTried.current) {
      autoTried.current = true
      verify(fromUrl)
    }
  })

  return (
    <>
      <PageHeader title="Check-in" description="Scan a booking's QR code with your phone camera, or paste the code from the link." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Verify a booking" />
          <CardBody className="space-y-4">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                verify(token)
              }}
              className="flex items-end gap-2"
            >
              <Field label="Check-in code" className="flex-1">
                {(id) => <Input id={id} value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />}
              </Field>
              <Button type="submit" loading={busy} disabled={token.trim().length < 10}>Check in</Button>
            </form>
            {busy && <LoadingBlock label="Checking…" />}
            {result?.ok && (
              <Alert tone="success">
                <p className="font-semibold">Checked in: {result.checkin.user.full_name}</p>
                <p>{result.checkin.resource.name} · {fmtRange(result.checkin.start_at, result.checkin.end_at, timezone)}</p>
                <p className="text-xs">Recorded at {fmtTime(result.checkin.checked_in_at, timezone)}</p>
              </Alert>
            )}
            {result && !result.ok && <Alert tone="error">{result.message}</Alert>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent check-ins" />
          {recent.loading && <LoadingBlock />}
          {recent.data && (
            <Table
              rows={recent.data}
              empty={<EmptyState title="No check-ins yet" />}
              columns={[
                { key: 'time', label: 'Time', render: (c) => fmtTime(c.checked_in_at, timezone) },
                { key: 'who', label: 'Person', render: (c) => c.user.full_name },
                { key: 'where', label: 'Resource', render: (c) => c.resource.name },
                { key: 'method', label: 'How', render: (c) => (c.method === 'qr' ? 'QR' : 'Manual') },
              ]}
            />
          )}
        </Card>
      </div>
    </>
  )
}
