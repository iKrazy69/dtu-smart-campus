import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { renderWithProviders } from '../test/render.jsx'
import { BookingCard } from './BookingCard.jsx'

const base = {
  id: 'b1',
  resource: { id: 'r1', name: 'Seminar Hall 1' },
  start_at: '2030-01-07T04:30:00Z',
  end_at: '2030-01-07T05:30:00Z',
  purpose: 'Club meeting',
  status: 'confirmed',
  can_cancel: true,
  has_qr: true,
  checked_in_at: null,
}

function renderCard(booking, handlers = {}) {
  return renderWithProviders(
    <ul>
      <BookingCard booking={booking} timezone="Asia/Kolkata" onCancel={handlers.onCancel ?? vi.fn()} onShowQr={handlers.onShowQr ?? vi.fn()} />
    </ul>,
  )
}

describe('BookingCard', () => {
  it('shows the time in the university time zone', () => {
    renderCard(base)
    expect(screen.getByText(/10:00–11:00/)).toBeInTheDocument()
    expect(screen.getByText('Confirmed')).toBeInTheDocument()
  })

  it('offers cancel and QR only when the API allows them', async () => {
    const onCancel = vi.fn()
    const user = userEvent.setup()
    renderCard(base, { onCancel })
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalledWith(base)
    expect(screen.getByRole('button', { name: 'Show QR' })).toBeInTheDocument()
  })

  it('hides actions that are not allowed', () => {
    renderCard({ ...base, can_cancel: false, has_qr: false, status: 'completed' })
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show QR' })).not.toBeInTheDocument()
  })
})
