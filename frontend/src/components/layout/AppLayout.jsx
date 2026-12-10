import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { notificationsApi } from '../../api/index.js'
import { useAuth } from '../../auth/context.js'
import { Logo } from './Logo.jsx'

const NAV = [
  { section: 'Book', items: [
    { to: '/dashboard', label: 'Dashboard' },
    { to: '/resources', label: 'Find a resource' },
    { to: '/bookings', label: 'My bookings' },
    { to: '/waitlist', label: 'Waitlist' },
  ] },
  { section: 'Manage', items: [
    { to: '/manage/bookings', label: 'Approvals & bookings', permission: 'bookings:review' },
    { to: '/manage/checkin', label: 'Check-in', permission: 'checkin:verify' },
    { to: '/manage/resources', label: 'Resources', permission: 'resources:schedule' },
    { to: '/analytics', label: 'Analytics', permission: 'analytics:view' },
  ] },
  { section: 'Admin', items: [
    { to: '/admin/users', label: 'Users', permission: 'users:manage' },
    { to: '/admin/audit', label: 'Audit log', permission: 'audit:read' },
  ] },
]

function NotificationBell() {
  const [count, setCount] = useState(0)
  const location = useLocation()

  useEffect(() => {
    let active = true
    const load = () =>
      notificationsApi
        .unreadCount()
        .then((r) => active && setCount(r.count))
        .catch(() => {})
    load()
    const timer = setInterval(load, 60000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [location.pathname])

  return (
    <NavLink to="/notifications" className="relative rounded-lg p-2 text-slate-600 hover:bg-slate-100" aria-label={`Notifications, ${count} unread`}>
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {count > 0 && (
        <span className="absolute -top-0.5 -right-0.5 min-w-5 rounded-full bg-red-600 px-1 text-center text-[11px] font-semibold leading-5 text-white">
          {count > 99 ? '99+' : count}
        </span>
      )}
    </NavLink>
  )
}

export default function AppLayout() {
  const { user, can, logout } = useAuth()
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)

  const sections = NAV.map((s) => ({ ...s, items: s.items.filter((i) => !i.permission || can(i.permission)) })).filter(
    (s) => s.items.length,
  )

  const signOut = async () => {
    await logout()
    navigate('/login')
  }

  return (
    <div className="min-h-screen lg:flex">
      <aside className={`${menuOpen ? 'block' : 'hidden'} border-b border-slate-200 bg-white lg:sticky lg:top-0 lg:block lg:h-screen lg:w-64 lg:shrink-0 lg:border-r lg:border-b-0`}>
        <div className="hidden h-16 items-center px-5 lg:flex">
          <Logo to="/dashboard" />
        </div>
        <nav aria-label="Main" className="space-y-5 px-3 py-4">
          {sections.map((section) => (
            <div key={section.section}>
              <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">{section.section}</p>
              <ul className="space-y-0.5">
                {section.items.map((item) => (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={() => setMenuOpen(false)}
                      className={({ isActive }) =>
                        `block rounded-lg px-3 py-2 text-sm font-medium ${isActive ? 'bg-brand-50 text-brand-800' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}`
                      }
                    >
                      {item.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2">
            <button type="button" className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden" onClick={() => setMenuOpen((v) => !v)} aria-label="Toggle menu" aria-expanded={menuOpen}>
              ☰
            </button>
            <div className="lg:hidden">
              <Logo to="/dashboard" />
            </div>
            <p className="hidden text-sm text-slate-500 lg:block">{user?.tenant?.name}</p>
          </div>
          <div className="flex items-center gap-2">
            <NotificationBell />
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium leading-tight text-slate-900">{user?.full_name}</p>
              <p className="text-xs capitalize text-slate-500">{user?.role}</p>
            </div>
            <button type="button" onClick={signOut} className="rounded-lg px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100">
              Sign out
            </button>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
