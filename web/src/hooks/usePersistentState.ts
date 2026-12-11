import { useEffect, useState } from 'react'

const PREFIX = 'gr-playground.'

/** useState that survives reloads via localStorage (falls back silently if storage is unavailable). */
export function usePersistentState<T>(key: string, initial: T) {
  const fullKey = PREFIX + key
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(fullKey)
      return raw === null ? initial : (JSON.parse(raw) as T)
    } catch {
      return initial
    }
  })

  useEffect(() => {
    try {
      localStorage.setItem(fullKey, JSON.stringify(value))
    } catch {
      /* private mode or quota: keep in-memory state only */
    }
  }, [fullKey, value])

  return [value, setValue] as const
}
