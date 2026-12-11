export const METRICS: Record<string, { label: string; description: string }> = {
  convergence: {
    label: 'Convergence',
    description:
      'Fraction of the observations still to come when the correct goal reaches rank 1 and stays there (0 if it never does). Higher is better.',
  },
  auc: {
    label: '1 − normalized AUC',
    description:
      'Area under the rank-of-correct-goal curve, divided by the worst case (always ranked last), subtracted from 1. Higher is better.',
  },
  ranked_first: {
    label: 'Ranked first',
    description: 'Fraction of observations at which the correct goal is ranked first. Higher is better.',
  },
  planner_runtime: {
    label: 'Planner run-time',
    description: 'Total time spent in planner calls during recognition, in seconds. Lower is better.',
  },
  planner_calls: {
    label: 'Planner calls',
    description: 'Number of planner calls made during recognition. Lower is better.',
  },
}
