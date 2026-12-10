// Route guards. They only decide what the browser SHOWS. Every rule is also
// enforced by the API, so hiding a page here is a convenience, not security.
import { Navigate, useLocation } from 'react-router'
import { PageSpinner } from '../components/ui/States.jsx'
import Forbidden from '../pages/Forbidden.jsx'
import { useAuth } from './context.js'

export function RequireAuth({ children }) {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <PageSpinner />
  if (status === 'anonymous') return <Navigate to="/login" replace state={{ from: location }} />
  return children
}

export function RequirePermission({ permission, children }) {
  const { can } = useAuth()
  return can(permission) ? children : <Forbidden />
}

export function RedirectIfAuthenticated({ children }) {
  const { status } = useAuth()
  if (status === 'loading') return <PageSpinner />
  if (status === 'authenticated') return <Navigate to="/dashboard" replace />
  return children
}
