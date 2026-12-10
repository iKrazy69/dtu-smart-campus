import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { SlotGrid } from './SlotGrid.jsx'

const slots = [
  { start_at: '2030-01-07T02:30:00Z', end_at: '2030-01-07T03:00:00Z', status: 'past' },
  { start_at: '2030-01-07T03:00:00Z', end_at: '2030-01-07T03:30:00Z', status: 'available' },
  { start_at: '2030-01-07T03:30:00Z', end_at: '2030-01-07T04:00:00Z', status: 'booked' },
]

describe('SlotGrid', () => {
  it('labels slots with local times and states, and disables past ones', async () => {
    const onSelect = vi.fn()
    const user = userEvent.setup()
    render(<SlotGrid slots={slots} selection={null} onSelect={onSelect} timezone="Asia/Kolkata" />)
    const past = screen.getByRole('button', { name: '08:00 to 08:30, Past' })
    expect(past).toBeDisabled()
    await user.click(screen.getByRole('button', { name: '08:30 to 09:00, Free' }))
    expect(onSelect).toHaveBeenCalledWith(1)
    await user.click(screen.getByRole('button', { name: '09:00 to 09:30, Booked' }))
    expect(onSelect).toHaveBeenCalledWith(2)
  })

  it('marks selected slots as pressed', () => {
    render(<SlotGrid slots={slots} selection={{ start: 1, end: 2 }} onSelect={() => {}} timezone="Asia/Kolkata" />)
    expect(screen.getByRole('button', { name: '08:30 to 09:00, Free' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: '08:00 to 08:30, Past' })).toHaveAttribute('aria-pressed', 'false')
  })
})
