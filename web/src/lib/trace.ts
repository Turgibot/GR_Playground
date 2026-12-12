// Folding a recorded trace into the state at every event, so the debugger can
// jump to any point (including backwards) without recomputing anything.

import type { PlanRecord, TraceEvent } from '../api/types'

export type GoalValue = number | null | boolean

export type GoalState = {
  /** The goal's variables (null: infinite, i.e. no plan). */
  values: Record<string, GoalValue | undefined>
  /** The loop iteration t at which each value was last assigned (to mark values left from an earlier t). */
  at: Record<string, number>
}

/** The recognizer's variables; which ones exist depends on the recognizer. */
export type Vars = {
  /** Goals still considered (2017: pruned goals leave G). */
  G?: string[]
  /** Every goal, in goal order (when G can shrink). */
  goal_labels?: string[]
  T?: number
  true_goal?: string
  g?: string
  t?: number
  observation?: number[]
  ranking?: string[]
  true_rank?: number
} & Record<string, unknown>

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
    const next: GoalState = { values: { ...goals[g]?.values, ...ch }, at: { ...goals[g]?.at } }
    for (const k of Object.keys(ch)) {
      changed.add(`goals.${g}.${k}`)
      if (t !== undefined) next.at[k] = t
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

/** Goals pruned so far (their `pruned` value is the t at which). */
export function prunedGoals(s: Snapshot): string[] {
  return Object.entries(s.goals)
    .filter(([, g]) => typeof g.values.pruned === 'number')
    .map(([label]) => label)
}

/**
 * The plans to draw at a snapshot. Before the loop over observations: the ideal
 * plans. In it: each goal's latest suffix; one left from an earlier t is stale
 * (not recomputed yet). Pruned goals have none. Inside a loop over goals
 * (`goalLoopLines`) the plan of the current g stands out.
 */
export function visiblePlans(
  s: Snapshot,
  goalLoopLines: Set<number>,
): { plan: PlanRecord; emphasis: boolean; stale: boolean }[] {
  const t = s.vars.t
  const pruned = new Set(prunedGoals(s))
  const source =
    t === undefined
      ? Object.values(s.idealPlans)
      : Object.values(s.suffixPlans).filter((p) => p.t !== null && p.t <= t && !pruned.has(p.goal))
  const perGoal = s.phase === 'line' && s.line !== null && goalLoopLines.has(s.line)
  return source.map((plan) => ({
    plan,
    emphasis: perGoal && plan.goal === s.vars.g,
    stale: t !== undefined && plan.t !== t,
  }))
}
