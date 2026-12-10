import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthContext } from '../auth/context.js'
import { ToastContext } from '../components/ui/toast-context.js'

export function authValue(overrides = {}) {
  const permissions = new Set(overrides.permissions ?? [])
  return {
    status: 'authenticated',
    user: { full_name: 'Test User', role: 'student', tenant: { name: 'Demo', timezone: 'Asia/Kolkata' } },
    role: 'student',
    timezone: 'Asia/Kolkata',
    login: async () => {},
    logout: async () => {},
    reloadUser: async () => {},
    can: (p) => permissions.has(p),
    ...overrides,
  }
}

export function renderWithProviders(ui, { auth = authValue(), path = '/', routes = null, notify = () => {} } = {}) {
  return render(
    <ToastContext.Provider value={{ notify }}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter initialEntries={[path]}>
          {routes ?? ui}
        </MemoryRouter>
      </AuthContext.Provider>
    </ToastContext.Provider>,
  )
}

export { Route, Routes }
