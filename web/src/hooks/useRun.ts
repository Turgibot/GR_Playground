import { useEffect, useRef, useState } from 'react'
import { ApiError, get, isLive } from '../api/client'
import type { RunDetail, RunResult, RunStatus, TraceEvent, TracePage } from '../api/types'
import { type Snapshot, snapshots } from '../lib/trace'

const POLL_MS = 400

type RunState = {
  key: string
  detail: RunDetail | null
  events: TraceEvent[]
  snaps: Snapshot[]
  status: RunStatus | null
  error: ApiError | null
}

export type Run = {
  detail: RunDetail | null
  events: TraceEvent[]
  snapshots: Snapshot[]
  status: RunStatus | null
  error: ApiError | null
}

const toApiError = (e: unknown) => (e instanceof ApiError ? e : new ApiError(String(e), null))

/**
 * A run's record and trace. Live: follows the trace while the run computes,
 * appending events as they arrive. Static: loads the recorded trace once.
 */
export function useRun(experimentId: string, runId: string | null, onSettled?: (status: RunStatus) => void): Run {
  const key = `${experimentId}/${runId}`
  const [state, setState] = useState<RunState | null>(null)
  const settled = useRef(onSettled)
  useEffect(() => {
    settled.current = onSettled
  })

  useEffect(() => {
    if (!runId) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const base = `experiments/${experimentId}/runs/${runId}`
    let events: TraceEvent[] = []
    let snaps: Snapshot[] = []
    let detail: RunDetail | null = null
    const publish = (status: RunStatus | null, error: ApiError | null = null) => {
      if (cancelled) return
      snaps = snapshots(events, snaps) // extends the previous snapshots
      setState({ key, detail, events, snaps, status, error })
    }

    const follow = async (start: number) => {
      try {
        const page = await get<TracePage>(`live/${base}/trace?start=${start}`)
        if (cancelled) return
        if (page.events.length) events = [...events, ...page.events]
        if (page.status === 'running') {
          publish('running')
          timer = setTimeout(() => void follow(page.next), POLL_MS)
        } else {
          const wasFollowing = detail?.status === 'running'
          detail = await get<RunDetail>(base) // now with its summary or error
          publish(detail.status)
          if (wasFollowing && !cancelled) settled.current?.(detail.status)
        }
      } catch (e) {
        publish(null, toApiError(e))
      }
    }

    ;(async () => {
      try {
        detail = await get<RunDetail>(base)
        if (cancelled) return
        if (isLive) {
          await follow(0)
        } else {
          events = await get<TraceEvent[]>(`${base}/trace`)
          publish(detail.status)
        }
      } catch (e) {
        publish(null, toApiError(e))
      }
    })()

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [experimentId, runId, key])

  const current = runId && state?.key === key ? state : null
  return {
    detail: current?.detail ?? null,
    events: current?.events ?? NONE,
    snapshots: current?.snaps ?? NO_SNAPS,
    status: current?.status ?? null,
    error: current?.error ?? null,
  }
}

const NONE: TraceEvent[] = []
const NO_SNAPS: Snapshot[] = []

/** Finished runs of an experiment; a change of `refresh` refetches. */
export function useRunList(experimentId: string, refresh: string): RunResult[] {
  const [state, setState] = useState<{ key: string; runs: RunResult[] } | null>(null)
  const key = `${experimentId}#${refresh}`
  useEffect(() => {
    let cancelled = false
    get<RunResult[]>(`experiments/${experimentId}/runs`).then(
      (runs) => !cancelled && setState({ key, runs }),
      () => !cancelled && setState({ key, runs: [] }),
    )
    return () => {
      cancelled = true
    }
  }, [experimentId, key])
  // Keep showing the previous list while a refresh loads.
  return state?.runs ?? []
}
