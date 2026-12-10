import { useEffect, useEffectEvent, useState } from 'react'
import { errorMessage } from '../api/client.js'

// Load data when the component appears and whenever `deps` change.
//
// Returns { data, error, loading, reload, setData }:
// - loading is true only while there is no answer yet for the current deps;
//   reload() refreshes in the background and keeps showing the current data.
// - answers that arrive after the deps changed again are ignored, so fast
//   typing in a search box never shows results for an older search.
// `deps` should be simple values (strings, numbers, booleans).
export function useApi(loader, deps = []) {
  const baseKey = JSON.stringify(deps)
  const [version, setVersion] = useState(0)
  const [result, setResult] = useState({ baseKey: null, key: null, data: null, error: null })
  const key = `${baseKey}#${version}`
  const runLoader = useEffectEvent(() => loader())

  useEffect(() => {
    let cancelled = false
    runLoader().then(
      (data) => !cancelled && setResult({ baseKey, key, data, error: null }),
      (error) => !cancelled && setResult({ baseKey, key, data: null, error: errorMessage(error) }),
    )
    return () => {
      cancelled = true
    }
  }, [key, baseKey])

  const current = result.baseKey === baseKey
  return {
    data: current ? result.data : null,
    error: current ? result.error : null,
    loading: !current,
    refreshing: result.key !== key,
    reload: () => setVersion((v) => v + 1),
    setData: (update) =>
      setResult((r) => ({ ...r, data: typeof update === 'function' ? update(r.data) : update })),
  }
}
