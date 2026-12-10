import { useEffect, useState } from 'react'
import { tenantsApi } from '../api/index.js'

export function useTenants() {
  const [tenants, setTenants] = useState([])
  useEffect(() => {
    tenantsApi.listPublic().then(setTenants).catch(() => setTenants([]))
  }, [])
  return tenants
}
