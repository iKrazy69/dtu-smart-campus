import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import { categoriesApi, resourcesApi } from '../api/index.js'
import { ResourceCard } from '../components/ResourceCard.jsx'
import { Field, Input, Select } from '../components/ui/Field.jsx'
import { PageHeader } from '../components/ui/PageHeader.jsx'
import { EmptyState, ErrorState, LoadingBlock } from '../components/ui/States.jsx'
import { useApi } from '../lib/useApi.js'

export default function Resources() {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('q') ?? '')
  const category = params.get('category') ?? ''
  const minCapacity = params.get('min_capacity') ?? ''
  const q = params.get('q') ?? ''

  const categories = useApi(() => categoriesApi.list(), [])
  const resources = useApi(
    () =>
      resourcesApi.list({
        q: q || undefined,
        category_id: category || undefined,
        min_capacity: minCapacity || undefined,
        limit: 100,
      }),
    [q, category, minCapacity],
  )

  // Wait until typing pauses before searching.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (search !== q) setFilter('q', search)
    }, 300)
    return () => clearTimeout(timer)
  })

  function setFilter(key, value) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader title="Find a resource" description="Rooms, halls, labs, courts and equipment you can book." />
      <div className="mb-6 grid gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-3">
        <Field label="Search">
          {(id) => <Input id={id} type="search" placeholder="Name, building or place" value={search} onChange={(e) => setSearch(e.target.value)} />}
        </Field>
        <Field label="Category">
          {(id) => (
            <Select id={id} value={category} onChange={(e) => setFilter('category', e.target.value)}>
              <option value="">All categories</option>
              {(categories.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="People (at least)">
          {(id) => <Input id={id} type="number" min={1} value={minCapacity} onChange={(e) => setFilter('min_capacity', e.target.value)} />}
        </Field>
      </div>

      {resources.loading && <LoadingBlock />}
      {resources.error && <ErrorState message={resources.error} onRetry={resources.reload} />}
      {resources.data && resources.data.items.length === 0 && (
        <EmptyState title="Nothing matches" description="Try a different search or clear the filters." />
      )}
      {resources.data && resources.data.items.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {resources.data.items.map((r) => (
            <ResourceCard key={r.id} resource={r} />
          ))}
        </div>
      )}
    </>
  )
}
