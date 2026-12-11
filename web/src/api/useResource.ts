import { useEffect, useState } from 'react'
import { ApiError, get } from './client'

// Successful responses are cached for the session; errors are not, so a page
// visited again after the server comes back retries.
const cache = new Map<string, unknown>()

export type Resource<T> = {
  data: T | null
  error: ApiError | null
  loading: boolean
}

type Settled<T> = { path: string; data: T | null; error: ApiError | null }

/** Fetch `path` through the data client; pass null to skip. */
export function useResource<T>(path: string | null): Resource<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null)

  useEffect(() => {
    if (path === null || cache.has(path)) return
    let cancelled = false
    get<T>(path).then(
      (data) => {
        cache.set(path, data)
        if (!cancelled) setSettled({ path, data, error: null })
      },
      (err: unknown) => {
        const error = err instanceof ApiError ? err : new ApiError(String(err), null)
        if (!cancelled) setSettled({ path, data: null, error })
      },
    )
    return () => {
      cancelled = true
    }
  }, [path])

  if (path === null) return { data: null, error: null, loading: false }
  if (cache.has(path)) return { data: cache.get(path) as T, error: null, loading: false }
  if (settled?.path === path) return { data: settled.data, error: settled.error, loading: false }
  return { data: null, error: null, loading: true }
}
