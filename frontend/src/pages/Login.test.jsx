import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { authValue, renderWithProviders, Route, Routes } from '../test/render.jsx'
import Login from './Login.jsx'

vi.mock('../api/index.js', () => ({
  tenantsApi: { listPublic: vi.fn(async () => [{ name: 'Demo University', slug: 'demo' }]) },
}))

const routes = (
  <Routes>
    <Route path="/login" element={<Login />} />
    <Route path="/dashboard" element={<p>Dashboard</p>} />
  </Routes>
)

describe('Login page', () => {
  let login
  beforeEach(() => {
    login = vi.fn(async () => ({}))
  })

  it('signs in with the selected university and goes to the dashboard', async () => {
    const user = userEvent.setup()
    renderWithProviders(null, { auth: authValue({ status: 'anonymous', login }), path: '/login', routes })
    await screen.findByRole('option', { name: 'Demo University' })
    await user.type(screen.getByLabelText('Email'), 'student@demo.example')
    await user.type(screen.getByLabelText('Password'), 'Correct-Horse-42')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(login).toHaveBeenCalledWith({ tenant_slug: 'demo', email: 'student@demo.example', password: 'Correct-Horse-42' })
    expect(await screen.findByText('Dashboard')).toBeInTheDocument()
  })

  it('shows the error from the API', async () => {
    login.mockRejectedValue({ response: { data: { error: { message: 'Invalid email or password' } } } })
    const user = userEvent.setup()
    renderWithProviders(null, { auth: authValue({ status: 'anonymous', login }), path: '/login', routes })
    await screen.findByRole('option', { name: 'Demo University' })
    await user.type(screen.getByLabelText('Email'), 'a@b.example')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password')
  })

  it('keeps the button disabled until the form is filled', async () => {
    renderWithProviders(null, { auth: authValue({ status: 'anonymous', login }), path: '/login', routes })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled())
  })
})
