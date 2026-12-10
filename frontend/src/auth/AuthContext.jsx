import { useCallback, useEffect, useMemo, useState } from 'react'
import { authApi } from '../api/index.js'
import { readCookie, refreshSession, setAccessToken, setSessionExpiredHandler } from '../api/client.js'
import { AuthContext } from './context.js'

export function AuthProvider({ children }) {
  // status: "loading" (checking the refresh cookie), "authenticated" or "anonymous"
  // No CSRF cookie means there was never a session in this browser, so we know
  // straight away that the visitor is anonymous and skip the refresh call.
  const [state, setState] = useState(() => ({
    status: readCookie('csrf_token') ? 'loading' : 'anonymous',
    user: null,
  }))

  useEffect(() => {
    setSessionExpiredHandler(() => setState({ status: 'anonymous', user: null }))
    // On page load, the refresh cookie (if any) gives us a new access token.
    if (!readCookie('csrf_token')) return
    refreshSession()
      .then((result) => setState({ status: 'authenticated', user: result.user }))
      .catch(() => setState({ status: 'anonymous', user: null }))
  }, [])

  const login = useCallback(async (credentials) => {
    const result = await authApi.login(credentials)
    setAccessToken(result.access_token)
    setState({ status: 'authenticated', user: result.user })
    return result.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } finally {
      setAccessToken(null)
      setState({ status: 'anonymous', user: null })
    }
  }, [])

  const reloadUser = useCallback(async () => {
    const user = await authApi.me()
    setState({ status: 'authenticated', user })
  }, [])

  const value = useMemo(() => {
    const permissions = new Set(state.user?.permissions ?? [])
    return {
      ...state,
      login,
      logout,
      reloadUser,
      can: (permission) => permissions.has(permission),
      role: state.user?.role ?? null,
      timezone: state.user?.tenant?.timezone ?? 'UTC',
    }
  }, [state, login, logout, reloadUser])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
