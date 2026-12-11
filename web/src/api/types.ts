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
