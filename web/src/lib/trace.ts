// Folding a recorded trace into the state at every event, so the debugger can
// jump to any point (including backwards) without recomputing anything.

import type { PlanRecord, TraceEvent } from '../api/types'

export type GoalState = {
  ideal_cost?: number | null
  suffix_cost?: number | null
  score?: number
  P?: number
  rank?: number
  /** The loop iteration t at which each value was last assigned (to mark values left from an earlier t). */
  at: Partial<Record<'suffix_cost' | 'score' | 'P' | 'rank', number>>
}

export type Vars = {
  G?: string[]
  T?: number
  true_goal?: string
  g?: string
  t?: number
  observation?: number[]
  delta?: number | null
  ranking?: string[]
  true_rank?: number
}

export type Snapshot = {
  seq: number
  phase: TraceEvent['phase']
  /** The line about to execute (null before the first and after the last). */
  line: number | null
  vars: Vars
  goals: Record<string, GoalState>
  /** What the previous line changed: 'delta', 'g', 'goals.A.P', ... */
  changed: Set<string>
  idealPlans: Record<string, PlanRecord>
  /** Latest suffix plan per goal (check plan.t against vars.t). */
  suffixPlans: Record<string, PlanRecord>
  plannerCalls: number
  planningTime: number
  elapsed: number
}

const EMPTY: Snapshot = {
  seq: -1,
  phase: 'start',
  line: null,
  vars: {},
  goals: {},
  changed: new Set(),
  idealPlans: {},
  suffixPlans: {},
  plannerCalls: 0,
  planningTime: 0,
  elapsed: 0,
}

function step(prev: Snapshot, e: TraceEvent): Snapshot {
  const vars: Vars = { ...prev.vars }
  const goals: Record<string, GoalState> = { ...prev.goals }
  const changed = new Set<string>()
  for (const [key, value] of Object.entries(e.changes)) {
    if (key === 'goals') continue
    ;(vars as Record<string, unknown>)[key] = value
    changed.add(key)
  }
  const t = vars.t
  for (const [g, ch] of Object.entries(e.changes.goals ?? {})) {
    const next: GoalState = { ...goals[g], ...ch, at: { ...goals[g]?.at } }
    for (const k of Object.keys(ch)) {
      changed.add(`goals.${g}.${k}`)
      if (k !== 'ideal_cost' && t !== undefined) next.at[k as keyof GoalState['at']] = t
    }
    goals[g] = next
  }
  let idealPlans = prev.idealPlans
  let suffixPlans = prev.suffixPlans
  for (const p of e.plans ?? []) {
    if (p.kind === 'ideal') idealPlans = { ...idealPlans, [p.goal]: p }
    else suffixPlans = { ...suffixPlans, [p.goal]: p }
  }
  return {
    seq: e.seq,
    phase: e.phase,
    line: e.line,
    vars,
    goals,
    changed,
    idealPlans,
    suffixPlans,
    plannerCalls: e.planner_calls,
    planningTime: e.planning_time,
    elapsed: e.elapsed,
  }
}

/** One snapshot per event. Pass the previous result to extend it when events were appended. */
export function snapshots(events: TraceEvent[], previous: Snapshot[] = []): Snapshot[] {
  const out = previous.length <= events.length ? previous.slice() : []
  let last = out.at(-1) ?? EMPTY
  for (let i = out.length; i < events.length; i++) {
    last = step(last, events[i])
    out.push(last)
  }
  return out
}

/** The ranking after each observation t = 1..N, from the trace (line 8's effect). */
export function rankingsFromSnapshots(snaps: Snapshot[]): string[][] {
  const out: string[][] = []
  for (const s of snaps) {
    const t = s.vars.t
    if (s.changed.has('ranking') && t !== undefined && t >= 1 && s.vars.ranking) out[t - 1] = s.vars.ranking
  }
  return out
}

/** The plans to draw at a snapshot: the phase's plans so far, the current goal's emphasized. */
export function visiblePlans(s: Snapshot): { plan: PlanRecord; emphasis: boolean }[] {
  const inLoop = s.vars.t !== undefined
  const source = inLoop
    ? Object.values(s.suffixPlans).filter((p) => p.t === s.vars.t)
    : Object.values(s.idealPlans)
  // Inside the loops over goals (lines 1-2, 5-7) the plan for the current g stands out.
  const perGoal = s.phase === 'line' && s.line !== 3 && s.line !== 4 && s.line !== 8
  return source.map((plan) => ({ plan, emphasis: perGoal && plan.goal === s.vars.g }))
}
