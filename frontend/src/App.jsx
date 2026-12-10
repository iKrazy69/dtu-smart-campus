import { Navigate, Route, Routes } from 'react-router'
import { RedirectIfAuthenticated, RequireAuth, RequirePermission } from './auth/guards.jsx'
import AppLayout from './components/layout/AppLayout.jsx'
import PublicLayout from './components/layout/PublicLayout.jsx'
import Analytics from './pages/admin/Analytics.jsx'
import AuditLog from './pages/admin/AuditLog.jsx'
import Users from './pages/admin/Users.jsx'
import BookingConfirmation from './pages/BookingConfirmation.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Landing from './pages/Landing.jsx'
import Login from './pages/Login.jsx'
import ManageBookings from './pages/manage/ManageBookings.jsx'
import CheckIn from './pages/manage/CheckIn.jsx'
import ManageResources from './pages/manage/ManageResources.jsx'
import ResourceEditor from './pages/manage/ResourceEditor.jsx'
import MyBookings from './pages/MyBookings.jsx'
import NotFound from './pages/NotFound.jsx'
import Notifications from './pages/Notifications.jsx'
import Register from './pages/Register.jsx'
import ResourceDetail from './pages/ResourceDetail.jsx'
import Resources from './pages/Resources.jsx'
import Settings from './pages/Settings.jsx'
import Waitlist from './pages/Waitlist.jsx'

const guard = (permission, element) => <RequirePermission permission={permission}>{element}</RequirePermission>

export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route index element={<RedirectIfAuthenticated><Landing /></RedirectIfAuthenticated>} />
        <Route path="login" element={<RedirectIfAuthenticated><Login /></RedirectIfAuthenticated>} />
        <Route path="register" element={<RedirectIfAuthenticated><Register /></RedirectIfAuthenticated>} />
      </Route>

      <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="resources" element={<Resources />} />
        <Route path="resources/:id" element={<ResourceDetail />} />
        <Route path="bookings" element={<MyBookings />} />
        <Route path="bookings/:id/confirmation" element={<BookingConfirmation />} />
        <Route path="waitlist" element={<Waitlist />} />
        <Route path="notifications" element={<Notifications />} />
        <Route path="settings" element={<Settings />} />

        <Route path="manage/bookings" element={guard('bookings:review', <ManageBookings />)} />
        <Route path="manage/checkin" element={guard('checkin:verify', <CheckIn />)} />
        <Route path="manage/resources" element={guard('resources:schedule', <ManageResources />)} />
        <Route path="manage/resources/new" element={guard('resources:write', <ResourceEditor />)} />
        <Route path="manage/resources/:id" element={guard('resources:schedule', <ResourceEditor />)} />
        <Route path="analytics" element={guard('analytics:view', <Analytics />)} />
        <Route path="admin/users" element={guard('users:manage', <Users />)} />
        <Route path="admin/audit" element={guard('audit:read', <AuditLog />)} />
        <Route path="home" element={<Navigate to="/dashboard" replace />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
