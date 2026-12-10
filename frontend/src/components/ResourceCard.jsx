import { Link } from 'react-router'
import { StatusBadge } from './ui/Badge.jsx'

export function ResourceCard({ resource }) {
  return (
    <Link
      to={`/resources/${resource.id}`}
      className="group flex flex-col rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:border-brand-600 hover:shadow-sm"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-brand-700">{resource.category.name}</p>
          <h3 className="mt-1 font-semibold text-slate-900 group-hover:text-brand-800">{resource.name}</h3>
        </div>
        {resource.status !== 'active' && <StatusBadge status={resource.status} />}
      </div>
      <p className="mt-2 text-sm text-slate-500">{[resource.building, `Up to ${resource.capacity} people`].filter(Boolean).join(' · ')}</p>
      {resource.facilities.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5">
          {resource.facilities.slice(0, 4).map((f) => (
            <li key={f} className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{f}</li>
          ))}
        </ul>
      )}
      <p className="mt-auto pt-4 text-xs text-slate-500">
        Open {resource.opening_time.slice(0, 5)}–{resource.closing_time.slice(0, 5)}
        {resource.requires_approval && ' · Needs approval'}
      </p>
    </Link>
  )
}
