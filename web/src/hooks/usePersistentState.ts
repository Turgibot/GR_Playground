import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from 'react'

const PREFIX = 'gr-playground.'

function read<T>(fullKey: string, initial: T): T {
  try {
    const raw = localStorage.getItem(fullKey)
    return raw === null ? initial : (JSON.parse(raw) as T)
  } catch {
    return initial
  }
}

/**
 * useState that survives reloads via localStorage (falls back silently if storage
 * is unavailable). The key may change (e.g. per experiment): the value is then
 * read from the new key, and a value is only ever written under its own key.
 */
export function usePersistentState<T>(key: string, initial: T): readonly [T, Dispatch<SetStateAction<T>>] {
  const fullKey = PREFIX + key
  const [state, setState] = useState<{ key: string; value: T; dirty: boolean }>(() => ({
    key: fullKey,
    value: read(fullKey, initial),
    dirty: false,
  }))
  const value = state.key === fullKey ? state.value : read(fullKey, initial)

  const setValue = useCallback<Dispatch<SetStateAction<T>>>(
    (action) =>
      setState((s) => {
        const prev = s.key === fullKey ? s.value : read(fullKey, initial)
        const next = typeof action === 'function' ? (action as (p: T) => T)(prev) : action
        return { key: fullKey, value: next, dirty: true }
      }),
    // `initial` is only a fallback for a missing entry; its identity does not matter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fullKey],
  )

  useEffect(() => {
    if (state.key !== fullKey || !state.dirty) return
    try {
      localStorage.setItem(fullKey, JSON.stringify(state.value))
    } catch {
      /* private mode or quota: keep in-memory state only */
    }
  }, [fullKey, state])

  return [value, setValue] as const
}

/** Store a value another page reads with usePersistentState (e.g. to open a run there). */
export function writePersistent<T>(key: string, value: T): void {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    /* storage unavailable */
  }
}

export function readPersistent<T>(key: string, initial: T): T {
  return read(PREFIX + key, initial)
}
