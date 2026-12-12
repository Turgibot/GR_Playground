// Debugger panels: pseudocode with breakpoints, variables, and the run's result.

import type { ReactNode } from 'react'
import type { ColumnSpec, PseudoLine, RunResult, ScalarSpec, VariablesView } from '../api/types'
import { METRICS } from '../lib/metrics'
import type { GoalValue, Snapshot } from '../lib/trace'
import { RankChart } from './RankChart'

const fmt = (v: number | null | undefined, digits = 1) =>
  v === null ? '∞' : v === undefined ? '—' : v.toFixed(digits)

export function CodePanel({
  title,
  lines,
  current,
  finished,
  breakpoints,
  onToggle,
}: {
  title: string
  lines: PseudoLine[]
  current: number | null
  finished: boolean
  breakpoints: Set<number>
  onToggle: (line: number) => void
}) {
  return (
    <section className="dbg-panel code-panel" aria-label="Pseudocode">
      <header className="dbg-panel-head">
        <h2>Algorithm</h2>
        <span className="muted small">{title}</span>
      </header>
      <ol className="code-lines">
        {lines.map((l) => {
          const isCurrent = l.line === current
          const hasBp = breakpoints.has(l.line)
          return (
            <li key={l.line} className="code-line" data-current={isCurrent} data-bp={hasBp}>
              <button
                type="button"
                className="code-gutter"
                aria-pressed={hasBp}
                aria-label={`${hasBp ? 'Remove' : 'Set'} breakpoint on line ${l.line}`}
                title="Toggle breakpoint (F9 toggles the current line)"
                onClick={() => onToggle(l.line)}
              >
                <span className="code-bp" aria-hidden="true" />
                {l.line}
              </button>
              <span className="code-arrow" aria-hidden="true">
                {isCurrent ? '▶' : ''}
              </span>
              <code style={{ paddingLeft: `${l.indent * 1.6}em` }}>{l.text}</code>
              {isCurrent && <span className="visually-hidden"> (next line to run)</span>}
            </li>
          )
        })}
      </ol>
      <p className="dbg-foot muted small">
        {finished
          ? 'Finished.'
          : current === null
            ? 'Not started: set breakpoints, then Continue or Step.'
            : 'Paused before the highlighted line.'}{' '}
        <kbd>F5</kbd> continue · <kbd>F10</kbd> step · <kbd>Shift</kbd>+<kbd>F10</kbd> step back · <kbd>F9</kbd>{' '}
        breakpoint
      </p>
    </section>
  )
}

type Config = Record<string, string | number | boolean>

function Scalar({ spec, snap, observations }: { spec: ScalarSpec; snap: Snapshot; observations: number }) {
  const v = snap.vars[spec.key]
  let body: ReactNode
  if (v === undefined || v === null) body = '—'
  else if (spec.kind === 'pose' && Array.isArray(v)) {
    body = `(${(v as number[])
      .slice(0, 3)
      .map((x) => x.toFixed(1))
      .join(', ')})`
  } else if (spec.kind === 'num') body = fmt(v as number)
  else if (spec.kind === 'count' && Array.isArray(v)) body = String(v.length)
  else if (spec.kind === 'bool') body = <span className={`bool-${v}`}>{String(v)}</span>
  else body = String(v)
  const of = spec.of ? ((snap.vars[spec.of] as number | undefined) ?? observations) : undefined
  return (
    <div className={snap.changed.has(spec.key) ? 'changed' : undefined} title={spec.title}>
      <dt>{spec.label}</dt>
      <dd>
        {body}
        {of !== undefined && <span className="muted"> of {spec.of} = {of}</span>}
        {spec.t0_note && snap.vars.t === 0 && <span className="muted"> {spec.t0_note}</span>}
      </dd>
    </div>
  )
}

function cellText(c: ColumnSpec, v: GoalValue | undefined): string {
  if (v === undefined) return '—'
  if (v === null) return '∞'
  if (typeof v === 'boolean') return String(v)
  if (c.kind === 'int') return String(v)
  if (c.kind === 'angle') return `${v.toFixed(1)}°`
  return v.toFixed(c.digits ?? 1)
}

export function VariablesPanel({
  snap,
  view,
  config,
  observations,
}: {
  snap: Snapshot | null
  view: VariablesView
  /** The run's options: some columns are shown only for some options. */
  config: Config
  observations: number
}) {
  if (!snap || snap.seq < 0) {
    return (
      <section className="dbg-panel vars-panel" aria-label="Variables">
        <header className="dbg-panel-head">
          <h2>Variables</h2>
        </header>
        <p className="muted small dbg-empty">Variables appear once the run starts.</p>
      </section>
    )
  }
  const { vars, goals, changed } = snap
  const all = vars.goal_labels ?? vars.G ?? Object.keys(goals)
  const columns = view.columns.filter((c) => !c.when || Object.entries(c.when).every(([k, v]) => config[k] === v))
  const val = (g: string, k: string) => goals[g]?.values[k]
  const num = (g: string, k: string) => {
    const v = val(g, k)
    return typeof v === 'number' ? v : undefined
  }
  // Bars relative to the largest P: with several goals every P is small.
  const maxP = Math.max(0, ...all.map((g) => num(g, 'P') ?? 0)) || 1
  // Rows follow the latest ranking (rank 1 on top); goals not ranked yet keep goal order, below.
  const byRank = all
    .map((g, i) => ({ g, i, r: num(g, 'rank') ?? Infinity }))
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map(({ g }) => g)
  const ch = (k: string) => (changed.has(k) ? 'changed' : undefined)
  const stale = (g: string, c: ColumnSpec) =>
    !c.static && vars.t !== undefined && goals[g]?.at[c.key] !== undefined && goals[g].at[c.key] !== vars.t
  const cellProps = (g: string, c: ColumnSpec) => {
    const old = stale(g, c)
    const cls = ['num', ch(`goals.${g}.${c.key}`), old ? 'stale' : undefined].filter(Boolean).join(' ')
    return { className: cls, title: old ? `Value from t = ${goals[g].at[c.key]}` : undefined }
  }

  return (
    <section className="dbg-panel vars-panel" aria-label="Variables">
      <header className="dbg-panel-head">
        <h2>Variables</h2>
        <span className="muted small">
          {snap.plannerCalls} planner calls · {snap.planningTime.toFixed(2)} s planning
        </span>
      </header>
      <dl className="vars-scalars">
        {view.scalars.map((spec) => (
          <Scalar key={spec.key} spec={spec} snap={snap} observations={observations} />
        ))}
      </dl>
      <div className="table-scroll">
        <table className="data-table compact vars-goals">
          <thead>
            <tr>
              <th scope="col">g</th>
              {columns.map((c) => (
                <th key={c.key} scope="col" className="num" title={c.title}>
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {byRank.map((g) => {
              const prunedAt = num(g, 'pruned')
              return (
                <tr key={g} data-current={g === vars.g} data-true={g === vars.true_goal} data-pruned={prunedAt !== undefined}>
                  <th scope="row">
                    {g}
                    {g === vars.true_goal && (
                      <span className="true-goal" title="The true goal of this problem">
                        {' '}
                        true
                      </span>
                    )}
                    {prunedAt !== undefined && (
                      <span className="pruned-note muted" title={`Pruned at t = ${prunedAt}`}>
                        pruned t={prunedAt}
                      </span>
                    )}
                  </th>
                  {columns.map((c) => {
                    const v = val(g, c.key)
                    if (c.kind === 'p') {
                      return (
                        <td key={c.key} {...cellProps(g, c)}>
                          {typeof v !== 'number' ? (
                            '—'
                          ) : (
                            <span className="p-cell">
                              <span className="p-bar" style={{ width: `${Math.round((v / maxP) * 100)}%` }} />
                              {v.toFixed(3)}
                            </span>
                          )}
                        </td>
                      )
                    }
                    return (
                      <td key={c.key} {...cellProps(g, c)}>
                        {cellText(c, v)}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {vars.ranking && (
        <p className={`vars-ranking small ${ch('ranking') ?? ''}`}>
          Ranking: {vars.ranking.join(' › ')}
          {vars.true_rank !== undefined && (
            <>
              {' '}
              · true goal {vars.true_goal} at rank <strong>{vars.true_rank}</strong>
            </>
          )}
        </p>
      )}
    </section>
  )
}

export function RunResultStrip({
  result,
  rankings,
  t,
}: {
  result: RunResult
  /** Ranking after each observation (from the summary, or rebuilt from the trace). */
  rankings: string[][]
  t: number | undefined
}) {
  const firsts = result.ranks_true.map((_, i) => rankings[i]?.[0])
  const nGoals = result.n_goals ?? rankings[0]?.length ?? Math.max(...result.ranks_true)
  return (
    <section className="dbg-panel result-strip" aria-label="Run result">
      <header className="dbg-panel-head">
        <h2>Result</h2>
        <span className="muted small">
          {result.planner_calls} planner calls · {result.planning_time.toFixed(1)} s planning · seed {result.seed}
        </span>
      </header>
      <div className="result-body">
        <div>
          <p className="small muted">
            Rank of the true goal ({result.true_goal}) after each observation, and the goal ranked first
          </p>
          <ol className="rank-chips">
            {result.ranks_true.map((r, i) => (
              <li
                key={i}
                data-first={r === 1}
                data-current={t === i + 1}
                title={`Observation ${i + 1}: ${result.true_goal} at rank ${r}${firsts[i] ? `; ranked first: ${firsts[i]}` : ''}`}
              >
                <span className="rank-chip-t">{i + 1}</span>
                {r}
                <span className="rank-chip-first" aria-label={`ranked first: ${firsts[i] ?? 'unknown'}`}>
                  {firsts[i] ?? '·'}
                </span>
              </li>
            ))}
          </ol>
        </div>
        <dl className="result-measures">
          {(['convergence', 'auc', 'ranked_first'] as const).map((m) => (
            <div key={m} title={METRICS[m].description}>
              <dt>{METRICS[m].label}</dt>
              <dd>{(result.measures[m] * 100).toFixed(0)}%</dd>
            </div>
          ))}
        </dl>
      </div>
      <RankChart
        ranks={result.ranks_true}
        nGoals={nGoals}
        firsts={firsts}
        trueGoal={result.true_goal}
        current={t}
      />
    </section>
  )
}
