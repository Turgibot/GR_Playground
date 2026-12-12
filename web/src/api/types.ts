export type ExperimentSummary = {
  id: string
  title: string
  kind: 'paper' | 'custom'
  year?: number
  summary: string
  /** What the paper reports: numbers comparable with our results, only figures, or nothing. */
  published?: 'numbers' | 'figures' | null
  /** The paper experiment whose problems this one runs, the default to compare with. */
  baseline?: string | null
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
  /** measures: values in the units of our results, so comparable; change: relative changes between experiments. */
  kind?: 'measures' | 'change'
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

export type MeanStd = { mean: number; std: number | null; n: number }

/** GET experiments/{id}/results: the experiment's batch runs as mean ± std per variant, and its single runs. */
export type ExperimentResults = {
  measures: { id: string; label: string; unit: string; better: 'higher' | 'lower'; description: string }[]
  problems_total: number | null
  batches: {
    batch: string
    seeds: number[]
    repeats: number
    variants: string[]
    problems: number
    runs_done: number
    runs_total: number
    started: string | null
    finished: string | null
    settings: Record<string, string | number | null>
    git_commit: string | null
  }[]
  variants: {
    variant: string
    label: string
    options: Record<string, string> | null
    runs: number
    problems: number
    measures: Record<string, MeanStd>
    /** One per seed and repeat; `complete` once it covers every problem. */
    passes: { seed: number; repeat: number; runs: number; complete: boolean; measures: Record<string, number> }[]
    /** Spread of the per-pass means over the complete passes. */
    pass_spread: Record<string, { min: number; max: number } & MeanStd>
    seeds: { seed: number; runs: number; measures: Record<string, MeanStd> }[]
  }[]
  /** Runs made one at a time from the Simulation page (not in the means). */
  runs: {
    id: string
    problem: string
    true_goal?: string
    variant: string
    seed?: number
    observations?: number
    created?: string
    values: Record<string, number>
  }[]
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

export type GoalSetPoint = { label: string; pose: Pose; note?: string }

/** One start and its goals (2016), as the 3D view draws them. */
export type GoalSet = {
  id: string
  scene: string
  title: string
  provenance?: string[]
  start: { label: string; pose: Pose }
  goals: GoalSetPoint[]
}

/** As stored: a start and goals, or a point set where each problem names its start (2017). */
export type StoredGoalSet = Omit<GoalSet, 'start' | 'goals'> & {
  start?: GoalSet['start']
  goals?: GoalSetPoint[]
  points?: GoalSetPoint[]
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
  /** Point-set datasets: the point the path leaves from. */
  start?: string
  goal: string
  kind: 'optimal' | 'detour' | 'rrtstar'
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
  start?: string
  goal: string
  kind: 'optimal' | 'detour' | 'rrtstar'
  solved: boolean
  length: number
  position_length: number
  path: Pose[]
  length_ratio_to_optimal?: number | null
  via?: { decoy: string; pose: Pose; path_index: number }
  generator?: { planner?: string; time_limit?: number }
  reused_from?: { dataset: string; problem: string }
}

export type ProblemDetail = {
  problem: Problem
  observation_sampling: string
  observations: Observation[]
}

// ---- recognizer runs ----

/** goal_loop: the line runs once per goal g (the 3D view emphasizes g's plan there). */
export type PseudoLine = { line: number; indent: number; text: string; goal_loop?: boolean }

export type Option = { id: string; label: string }
export type Preset = { id: string; label: string; options: Record<string, string> }

/** A variable shown above the goals table. */
export type ScalarSpec = {
  key: string
  label: string
  kind: 'int' | 'num' | 'pose' | 'goal' | 'bool' | 'count'
  title?: string
  /** Show "of <key> = n" after the value (e.g. t of T). */
  of?: string
  /** Shown after the value when t = 0. */
  t0_note?: string
}

/** A per-goal column of the goals table. */
export type ColumnSpec = {
  key: string
  label: string
  kind: 'num' | 'int' | 'p' | 'angle'
  title?: string
  digits?: number
  /** Set once, before the loop: never shown as left over from an earlier t. */
  static?: boolean
  /** Shown only when the run's options match. */
  when?: Record<string, string>
}

export type VariablesView = { scalars: ScalarSpec[]; columns: ColumnSpec[] }

export type Algorithm = {
  recognizer: string
  title: string
  config: Record<string, string | number | boolean>
  defaults: Record<string, string | number | boolean>
  /** Settings a run chooses from dropdowns. */
  options: Record<string, Option[]>
  /** Named combinations of options (a paper's variants); may be empty. */
  presets: Preset[]
  view: VariablesView
  /** The listing for every combination of options. */
  pseudocode: { options: Record<string, string>; lines: PseudoLine[] }[]
}

export type PlanRecord = {
  kind: 'ideal' | 'suffix'
  /** How a suffix was made: by the planner, trimmed from the previous one, the ideal plan, or read off a distance field. */
  source?: 'planner' | 'trimmed' | 'ideal' | 'field'
  goal: string
  t: number | null
  /** null when the planner did not reach the goal */
  cost: number | null
  solved: boolean
  time: number
  poses: Pose[]
}

/** A goal's variables as a line changed them (null: infinite, i.e. no plan). */
export type GoalChanges = Record<string, number | null | boolean>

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
  /** Short name of the options (a preset id, or the scoring for 2016 runs). */
  tag?: string
  config: Record<string, string | number | boolean>
  pseudocode: PseudoLine[]
  created: string
}

export type RunResult = {
  id: string
  label: string
  problem: string
  true_goal: string
  tag?: string
  options?: Record<string, string>
  scoring: string
  /** Goals pruned, and the observation at which. */
  pruned?: Record<string, number> | null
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
