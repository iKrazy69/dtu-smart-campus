// Every API call the app makes, in one place.
import { api, csrfHeaders } from './client.js'

const data = (promise) => promise.then((response) => response.data)

export const tenantsApi = {
  listPublic: () => data(api.get('/tenants/public')),
}

export const authApi = {
  login: (body) => data(api.post('/auth/login', body)),
  register: (body) => data(api.post('/auth/register', body)),
  logout: () => api.post('/auth/logout', null, { headers: csrfHeaders(), skipAuthRetry: true }),
  me: () => data(api.get('/auth/me')),
}

export const usersApi = {
  updateMe: (body) => data(api.patch('/users/me', body)),
  changePassword: (body) => api.post('/users/me/password', body),
  list: (params) => data(api.get('/users', { params })),
  create: (body) => data(api.post('/users', body)),
  update: (id, body) => data(api.patch(`/users/${id}`, body)),
}

export const categoriesApi = {
  list: () => data(api.get('/categories')),
  create: (body) => data(api.post('/categories', body)),
  update: (id, body) => data(api.patch(`/categories/${id}`, body)),
  remove: (id) => api.delete(`/categories/${id}`),
}

export const resourcesApi = {
  list: (params) => data(api.get('/resources', { params })),
  get: (id) => data(api.get(`/resources/${id}`)),
  create: (body) => data(api.post('/resources', body)),
  update: (id, body) => data(api.patch(`/resources/${id}`, body)),
  setManagers: (id, userIds) => data(api.put(`/resources/${id}/managers`, { user_ids: userIds })),
  schedule: (id) => data(api.get(`/resources/${id}/schedule`)),
  setSchedule: (id, days) => data(api.put(`/resources/${id}/schedule`, { days })),
  blocks: (id, params) => data(api.get(`/resources/${id}/blocks`, { params })),
  createBlock: (id, body) => data(api.post(`/resources/${id}/blocks`, body)),
  deleteBlock: (id, blockId) => api.delete(`/resources/${id}/blocks/${blockId}`),
  availability: (id, date) => data(api.get(`/resources/${id}/availability`, { params: { date } })),
}

export const policiesApi = {
  get: () => data(api.get('/policies')),
  update: (body) => data(api.put('/policies', body)),
}

export const bookingsApi = {
  create: (body) => data(api.post('/bookings', body)),
  mine: (params) => data(api.get('/bookings/me', { params })),
  list: (params) => data(api.get('/bookings', { params })),
  get: (id) => data(api.get(`/bookings/${id}`)),
  cancel: (id, reason) => data(api.post(`/bookings/${id}/cancel`, { reason: reason || null })),
  approve: (id, note) => data(api.post(`/bookings/${id}/approve`, { note: note || null })),
  reject: (id, note) => data(api.post(`/bookings/${id}/reject`, { note: note || null })),
  qrSvg: (id) => data(api.get(`/bookings/${id}/qr`, { responseType: 'text' })),
  manualCheckin: (id) => data(api.post(`/bookings/${id}/checkin`)),
  exportCsv: (params) => data(api.get('/bookings/export.csv', { params, responseType: 'blob' })),
}

export const waitlistApi = {
  join: (body) => data(api.post('/waitlist', body)),
  mine: (params) => data(api.get('/waitlist/me', { params })),
  staff: (params) => data(api.get('/waitlist', { params })),
  accept: (id) => data(api.post(`/waitlist/${id}/accept`)),
  decline: (id) => data(api.post(`/waitlist/${id}/decline`)),
  leave: (id) => api.delete(`/waitlist/${id}`),
}

export const checkinApi = {
  verify: (token) => data(api.post('/checkin/verify', { token })),
  list: (params) => data(api.get('/checkins', { params })),
}

export const notificationsApi = {
  list: (params) => data(api.get('/notifications', { params })),
  unreadCount: () => data(api.get('/notifications/unread-count')),
  read: (id) => data(api.post(`/notifications/${id}/read`)),
  readAll: () => data(api.post('/notifications/read-all')),
}

export const analyticsApi = {
  dashboard: (params) => data(api.get('/analytics/dashboard', { params })),
}

export const auditApi = {
  list: (params) => data(api.get('/audit-logs', { params })),
}
