// One configured Axios instance for the whole app.
//
// Access token: kept in this module's memory only (never localStorage), so a
// script injected into the page cannot read it from storage. It disappears when
// the tab closes; the httpOnly refresh cookie then restores the session.
//
// On a 401, the request is retried once after a refresh. Only ONE refresh runs
// at a time (refreshPromise): parallel refreshes with the same rotating token
// would look like token theft to the server and log the user out.
import axios from 'axios'

let accessToken = null
let refreshPromise = null
let onSessionExpired = () => {}

export function setAccessToken(token) {
  accessToken = token
}

export function getAccessToken() {
  return accessToken
}

export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler
}

export function readCookie(name) {
  const entry = document.cookie.split('; ').find((row) => row.startsWith(`${name}=`))
  return entry ? decodeURIComponent(entry.slice(name.length + 1)) : ''
}

export function csrfHeaders() {
  return { 'X-CSRF-Token': readCookie('csrf_token') }
}

export const api = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
  timeout: 15000,
})

api.interceptors.request.use((config) => {
  if (accessToken && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${accessToken}`
  }
  return config
})

export function refreshSession() {
  if (!refreshPromise) {
    refreshPromise = api
      .post('/auth/refresh', null, { headers: csrfHeaders(), skipAuthRetry: true })
      .then((response) => {
        setAccessToken(response.data.access_token)
        return response.data
      })
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config
    const expired = error.response?.status === 401
    if (expired && original && !original.skipAuthRetry && !original.retried && accessToken) {
      original.retried = true
      try {
        await refreshSession()
        original.headers.Authorization = `Bearer ${accessToken}`
        return api(original)
      } catch {
        setAccessToken(null)
        onSessionExpired()
      }
    }
    throw error
  },
)

// Turn any API error into one readable sentence.
export function errorMessage(error, fallback = 'Something went wrong. Please try again.') {
  const body = error?.response?.data
  if (body?.error?.code === 'validation_error' && Array.isArray(body.error.details)) {
    const first = body.error.details[0]
    if (first) {
      const field = first.loc?.filter((part) => part !== 'body').join('.')
      return field ? `${field}: ${first.msg}` : first.msg
    }
  }
  if (body?.error?.message) return body.error.message
  if (error?.code === 'ECONNABORTED') return 'The server took too long to answer.'
  if (error?.message === 'Network Error') return 'Cannot reach the server. Is the API running?'
  return fallback
}
