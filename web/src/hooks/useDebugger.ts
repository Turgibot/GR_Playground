import { useEffect, useMemo, useRef, useState } from 'react'
import type { RunStatus } from '../api/types'
import type { Focus } from '../components/SceneView'
import { prunedGoals, type Snapshot, visiblePlans } from '../lib/trace'

export type Mode = 'paused' | 'continue' | 'play'

type Pos = { runId: string | null; cursor: number; mode: Mode }

/** Events per second at 1× playback. */
export const BASE_RATE = 4

function nextBreakpoint(snaps: Snapshot[], from: number, bps: Set<number>): number | null {
  for (let i = from + 1; i < snaps.length; i++) {
    const line = snaps[i].line
    if (line !== null && bps.has(line)) return i
  }
  return null
}

/**
 * A cursor over a run's events, driven like a debugger. The cursor never passes
 * the events computed so far; 'continue' follows the computation until it
 * reaches a breakpoint, 'play' steps on a timer and pauses at breakpoints.
 */
export function useDebugger(
  runId: string | null,
  snaps: Snapshot[],
  status: RunStatus | null,
  breakpoints: Set<number>,
  speed: number,
) {
  const [pos, setPos] = useState<Pos>({ runId: null, cursor: 0, mode: 'paused' })
  const base: Pos = pos.runId === runId ? pos : { runId, cursor: 0, mode: 'paused' }
  const last = snaps.length - 1
  const running = status === 'running'

  // The effective position: 'continue' is resolved against the events so far.
  let cursor = Math.max(0, Math.min(base.cursor, last))
  let mode = base.mode
  if (mode === 'continue') {
    const hit = nextBreakpoint(snaps, base.cursor, breakpoints)
    if (hit !== null) {
      cursor = hit
      mode = 'paused'
    } else if (!running && last >= 0) {
      cursor = last
      mode = 'paused'
    } else {
      cursor = Math.max(0, last)
    }
  } else if (mode === 'play' && !running && cursor >= last && last >= 0) {
    mode = 'paused'
  }

  const live = useRef({ runId, snaps, breakpoints, running, last })
  useEffect(() => {
    live.current = { runId, snaps, breakpoints, running, last }
  })

  useEffect(() => {
    if (mode !== 'play') return
    const timer = setInterval(() => {
      setPos((p) => {
        const s = live.current
        if (p.runId !== s.runId || p.mode !== 'play') return p
        const next = p.cursor + 1
        if (next > s.last) return s.running ? p : { ...p, mode: 'paused' }
        const line = s.snaps[next].line
        return { ...p, cursor: next, mode: line !== null && s.breakpoints.has(line) ? 'paused' : 'play' }
      })
    }, 1000 / (BASE_RATE * speed))
    return () => clearInterval(timer)
  }, [mode, speed])

  const set = (c: number, m: Mode) => setPos({ runId, cursor: Math.max(0, c), mode: m })
  return {
    cursor,
    mode,
    last,
    snap: snaps[cursor] ?? null,
    step: () => set(Math.min(cursor + 1, Math.max(0, last)), 'paused'),
    back: () => set(cursor - 1, 'paused'),
    cont: () => set(cursor, 'continue'),
    play: () => set(cursor, 'play'),
    pause: () => set(cursor, 'paused'),
    reset: () => set(0, 'paused'),
    seek: (i: number) => set(i, 'paused'),
    /** Freeze the effective position (call before changing breakpoints). */
    commit: () => set(cursor, mode),
    /** Begin a new run in the given mode. */
    begin: (newRunId: string, m: Mode) => setPos({ runId: newRunId, cursor: 0, mode: m }),
  }
}

/** What the 3D view should show for a snapshot (plan keys are unique per run, for its tube cache). */
export function useFocus(snap: Snapshot | null, runId: string | null, goalLoopLines: Set<number>): Focus | null {
  return useMemo(() => {
    if (!snap || !runId) return null
    return {
      t: snap.vars.t ?? null,
      plans: visiblePlans(snap, goalLoopLines).map(({ plan, emphasis, stale }) => ({
        key: `${runId}:${plan.kind}:${plan.goal}:${plan.t}`,
        poses: plan.poses,
        emphasis,
        stale,
      })),
      pruned: prunedGoals(snap),
    }
  }, [snap, runId, goalLoopLines])
}
