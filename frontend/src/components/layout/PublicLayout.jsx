import { Outlet } from 'react-router'
import { LinkButton } from '../ui/Button.jsx'
import { Logo } from './Logo.jsx'

export default function PublicLayout() {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Logo />
          <nav className="flex gap-2">
            <LinkButton to="/login" variant="ghost">Sign in</LinkButton>
            <LinkButton to="/register">Create account</LinkButton>
          </nav>
        </div>
      </header>
      <main className="flex-1">
        <Outlet />
      </main>
      <footer className="border-t border-slate-200 bg-white py-6 text-center text-xs text-slate-500">
        Independent student project. Not affiliated with or endorsed by any university.
      </footer>
    </div>
  )
}
