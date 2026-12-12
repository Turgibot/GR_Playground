/** The measures, in the units the results endpoint and the papers' tables use. Ids match server/gr_server/engine/results.py. */
export type MetricId = 'convergence' | 'ranked_first' | 'auc' | 'planner_calls' | 'planning_time'

export const METRIC_ORDER: MetricId[] = ['convergence', 'ranked_first', 'auc', 'planner_calls', 'planning_time']

export const METRICS: Record<string, { label: string; unit: string; better: 'higher' | 'lower'; digits: number; description: string }> = {
  convergence: {
    label: 'Convergence',
    unit: '%',
    better: 'higher',
    digits: 1,
    description:
      'Share of the observations still to come when the correct goal reaches rank 1 and stays there (0 if it never does). Higher is better.',
  },
  ranked_first: {
    label: 'Ranked first',
    unit: '%',
    better: 'higher',
    digits: 1,
    description: 'Share of observations at which the correct goal is ranked first. Higher is better.',
  },
  auc: {
    label: '1 − normalized AUC',
    unit: '%',
    better: 'higher',
    digits: 1,
    description:
      'Area under the rank-of-correct-goal curve, divided by the worst case (always ranked last), subtracted from 1. Higher is better.',
  },
  planner_calls: {
    label: 'Planner calls',
    unit: '',
    better: 'lower',
    digits: 1,
    description: 'Number of planner calls made during recognition. Lower is better.',
  },
  planning_time: {
    label: 'Planner run-time',
    unit: 's',
    better: 'lower',
    digits: 2,
    description: 'Total time spent in planner calls during recognition, in seconds. Lower is better.',
  },
}

export function metricTitle(id: string): string {
  const m = METRICS[id]
  if (!m) return id
  return m.unit ? `${m.label} (${m.unit})` : m.label
}

export function formatValue(id: string, v: number): string {
  return v.toFixed(METRICS[id]?.digits ?? 2)
}
