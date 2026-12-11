import type { ReactNode } from 'react'
import type { ExperimentSummary } from './api/types'
import { useResource } from './api/useResource'
import { AppStateContext } from './appState'
import { usePersistentState } from './hooks/usePersistentState'

export function AppStateProvider({ children }: { children: ReactNode }) {
  const experiments = useResource<ExperimentSummary[]>('experiments')
  const [storedId, setStoredId] = usePersistentState<string | null>('experiment', null)

  const experimentId =
    storedId !== null && experiments.data?.some((e) => e.id === storedId) ? storedId : null

  return (
    <AppStateContext.Provider value={{ experiments, experimentId, loadExperiment: setStoredId }}>
      {children}
    </AppStateContext.Provider>
  )
}
