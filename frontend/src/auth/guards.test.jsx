import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { authValue, renderWithProviders, Route, Routes } from '../test/render.jsx'
import { RequireAuth, RequirePermission } from './guards.jsx'

const routes = (
  <Routes>
    <Route path="/login" element={<p>Login page</p>} />
    <Route path="/secret" element={<RequireAuth><p>Secret page</p></RequireAuth>} />
    <Route path="/admin" element={<RequireAuth><RequirePermission permission="users:manage"><p>Admin page</p></RequirePermission></RequireAuth>} />
  </Routes>
)

describe('route guards', () => {
  it('sends anonymous visitors to the login page', () => {
    renderWithProviders(null, { auth: authValue({ status: 'anonymous', user: null }), path: '/secret', routes })
    expect(screen.getByText('Login page')).toBeInTheDocument()
  })

  it('shows a spinner while the session is being checked', () => {
    renderWithProviders(null, { auth: authValue({ status: 'loading', user: null }), path: '/secret', routes })
    expect(screen.getByRole('status')).toBeInTheDocument()
  })

  it('lets signed-in users through', () => {
    renderWithProviders(null, { path: '/secret', routes })
    expect(screen.getByText('Secret page')).toBeInTheDocument()
  })

  it('hides pages that need a permission the user lacks', () => {
    renderWithProviders(null, { path: '/admin', routes })
    expect(screen.queryByText('Admin page')).not.toBeInTheDocument()
    expect(screen.getByText(/do not have access/i)).toBeInTheDocument()
  })

  it('shows pages when the permission is present', () => {
    renderWithProviders(null, { auth: authValue({ permissions: ['users:manage'] }), path: '/admin', routes })
    expect(screen.getByText('Admin page')).toBeInTheDocument()
  })
})
