import { createContext, useContext } from 'react'
import type { ExperimentSummary } from './api/types'
import type { Resource } from './api/useResource'

export type AppState = {
  experiments: Resource<ExperimentSummary[]>
  /** The loaded experiment, or null if none is loaded (or the stored one no longer exists). */
  experimentId: string | null
  loadExperiment: (id: string | null) => void
}

export const AppStateContext = createContext<AppState | null>(null)

export function useAppState(): AppState {
  const v = useContext(AppStateContext)
  if (!v) throw new Error('useAppState outside AppStateProvider')
  return v
}
