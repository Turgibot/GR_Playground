export type ExperimentSummary = {
  id: string
  title: string
  kind: 'paper' | 'custom'
  year?: number
  summary: string
}

export type ExperimentConfig = {
  scene?: string
  goalset?: string
  /** Dataset of observed paths (datasets/<id>). */
  observations?: string
  /** How a path becomes observations: even:<n> | spacing:<frac> | waypoints. */
  observation_sampling?: string
}

export type Experiment = {
  id: string
  title: string
  kind: 'paper' | 'custom'
  config?: ExperimentConfig
  paper?: {
    authors: string
    title: string
    venue: string
    year: number
    section?: string
  }
  summary: string
  environment: { name: string; robot: string; notes?: string }
  goals: { count: number; description: string; labels: string[] }
  start: string
  problems: { count: number; description: string }
  recognizer: {
    algorithm: string
    planner: string
    cost: string
    score: string
    variants: { id: string; label: string }[]
  }
  metrics: string[]
  unknowns?: string[]
}

export type PublishedTable = {
  id: string
  title: string
  columns: { key: string; label: string; better: 'higher' | 'lower' }[]
  rows: { variant: string; label: string; values: Record<string, number> }[]
}

export type Published = {
  experiment: string
  source: string
  numeric: boolean
  note: string
  tables?: PublishedTable[]
  figures?: { ref: string; caption: string }[]
  findings: string[]
}

// Shape will be fixed once the engine exists; kept open on purpose.
export type RunSummary = {
  id: string
  label?: string
  created?: string
  [key: string]: unknown
}

/** x, y, z, qx, qy, qz, qw: robot reference point and unit quaternion, planner frame (z up). */
export type Pose = [number, number, number, number, number, number, number]

export type GoalSet = {
  id: string
  scene: string
  title: string
  provenance?: string[]
  start: { label: string; pose: Pose }
  goals: { label: string; pose: Pose; note?: string }[]
}

/** Live only (mesh license): triangles as flat xyz arrays, three vertices per triangle. */
export type SceneGeometry = {
  scene: string
  frame: string
  bounds: { min: [number, number, number]; max: [number, number, number] }
  levels?: { slab_top_z: number; slab_bottom_z: number }
  environment: number[]
  robot: number[]
}

export type ProblemSummary = {
  id: string
  goal: string
  kind: 'optimal' | 'detour'
  solved: boolean
  length: number
  states: number
}

export type ProblemList = {
  dataset: { id: string; title: string; scene: string; goalset: string; created: string; generator: Record<string, unknown> }
  observation_sampling: string
  problems: ProblemSummary[]
}

export type Observation = { index: number; pose: Pose; s: number }

export type Problem = {
  id: string
  goal: string
  kind: 'optimal' | 'detour'
  solved: boolean
  length: number
  position_length: number
  path: Pose[]
  length_ratio_to_optimal?: number | null
  via?: { decoy: string; pose: Pose; path_index: number }
}

export type ProblemDetail = {
  problem: Problem
  observation_sampling: string
  observations: Observation[]
}

// ---- recognizer runs ----

export type PseudoLine = { line: number; indent: number; text: string }

export type Algorithm = {
  recognizer: string
  title: string
  config: Record<string, string | number | boolean>
  defaults: Record<string, string | number | boolean>
  options: { scoring: string[] }
  /** Pseudocode per scoring option (the scoring line differs). */
  pseudocode: Record<string, PseudoLine[]>
}

export type PlanRecord = {
  kind: 'ideal' | 'suffix'
  goal: string
  t: number | null
  /** null when the planner did not reach the goal */
  cost: number | null
  solved: boolean
  time: number
  poses: Pose[]
}

export type GoalChanges = {
  ideal_cost?: number | null
  suffix_cost?: number | null
  score?: number
  P?: number
  rank?: number
}

/** Recorded just before `line` executes; `changes` are the effects of the line before it. */
export type TraceEvent = {
  seq: number
  phase: 'start' | 'line' | 'done'
  line: number | null
  changes: { goals?: Record<string, GoalChanges> } & Record<string, unknown>
  planner_calls: number
  planning_time: number
  elapsed: number
  plans?: PlanRecord[]
}

export type RunStatus = 'running' | 'done' | 'error' | 'interrupted'

export type RunRecord = {
  id: string
  experiment: string
  problem: string
  config: Record<string, string | number | boolean>
  pseudocode: PseudoLine[]
  created: string
}

export type RunResult = {
  id: string
  label: string
  problem: string
  true_goal: string
  scoring: string
  seed: number
  observations: number
  ranks_true: number[]
  /** Full ranking after each observation (runs recorded before this field: rebuilt from the trace). */
  rankings?: string[][]
  n_goals?: number
  measures: { convergence: number; auc: number; ranked_first: number }
  planner_calls: number
  planning_time: number
  wall_time: number
  events: number
  created: string
  finished: string
}

export type RunDetail = {
  run: RunRecord
  status: RunStatus
  summary: RunResult | null
  error: { error: string; traceback?: string } | null
}

export type TracePage = { status: RunStatus; start: number; events: TraceEvent[]; next: number }
