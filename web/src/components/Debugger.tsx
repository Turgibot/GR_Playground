// Debugger panels: pseudocode with breakpoints, variables, and the run's result.

import type { PseudoLine, RunResult } from '../api/types'
import { METRICS } from '../lib/metrics'
import { RankChart } from './RankChart'
import type { Snapshot } from '../lib/trace'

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

export function VariablesPanel({ snap, observations }: { snap: Snapshot | null; observations: number }) {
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
  const G = vars.G ?? Object.keys(goals)
  // Bars relative to the largest P: with several goals every P is small.
  const maxP = Math.max(0, ...G.map((g) => goals[g]?.P ?? 0)) || 1
  // Rows follow the latest ranking (rank 1 on top); goals not ranked yet keep goal order, below.
  const byRank = G.map((g, i) => ({ g, i, r: goals[g]?.rank ?? Infinity }))
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map(({ g }) => g)
  const ch = (k: string) => (changed.has(k) ? 'changed' : undefined)
  const stale = (g: string, k: 'suffix_cost' | 'score' | 'P' | 'rank') =>
    vars.t !== undefined && goals[g]?.at[k] !== undefined && goals[g].at[k] !== vars.t
  const cell = (g: string, k: 'suffix_cost' | 'score' | 'P' | 'rank') => {
    const cls = [ch(`goals.${g}.${k}`), stale(g, k) ? 'stale' : undefined].filter(Boolean).join(' ')
    return { className: `num ${cls}`, title: stale(g, k) ? `Value from t = ${goals[g].at[k]}` : undefined }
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
        <div className={ch('t')}>
          <dt>t</dt>
          <dd>
            {vars.t ?? '—'} <span className="muted">of T = {vars.T ?? observations}</span>
          </dd>
        </div>
        <div className={ch('g')}>
          <dt>g</dt>
          <dd>{vars.g ?? '—'}</dd>
        </div>
        <div className={ch('delta')}>
          <dt>Δ</dt>
          <dd>{fmt(vars.delta)}</dd>
        </div>
        <div className={ch('observation')}>
          <dt>O_t(t)</dt>
          <dd>
            {vars.observation
              ? `(${vars.observation
                  .slice(0, 3)
                  .map((v) => v.toFixed(1))
                  .join(', ')})`
              : '—'}
            {vars.t === 0 && <span className="muted"> start, O(∅)</span>}
          </dd>
        </div>
      </dl>
      <div className="table-scroll">
        <table className="data-table compact vars-goals">
          <thead>
            <tr>
              <th scope="col">g</th>
              <th scope="col" className="num" title="Cost of the ideal plan from the start">
                cost(m̄_g)
              </th>
              <th scope="col" className="num" title="Cost of the plan from the current observation">
                cost(m′_g)
              </th>
              <th scope="col" className="num">score</th>
              <th scope="col" className="num">P</th>
              <th scope="col" className="num">rank</th>
            </tr>
          </thead>
          <tbody>
            {byRank.map((g) => {
              const s = goals[g]
              return (
                <tr key={g} data-current={g === vars.g} data-true={g === vars.true_goal}>
                  <th scope="row">
                    {g}
                    {g === vars.true_goal && (
                      <span className="true-goal" title="The true goal of this problem">
                        {' '}
                        true
                      </span>
                    )}
                  </th>
                  <td className={`num ${ch(`goals.${g}.ideal_cost`) ?? ''}`}>{fmt(s?.ideal_cost)}</td>
                  <td {...cell(g, 'suffix_cost')}>{fmt(s?.suffix_cost)}</td>
                  <td {...cell(g, 'score')}>{fmt(s?.score, 3)}</td>
                  <td {...cell(g, 'P')}>
                    {s?.P === undefined ? (
                      '—'
                    ) : (
                      <span className="p-cell">
                        <span className="p-bar" style={{ width: `${Math.round((s.P / maxP) * 100)}%` }} />
                        {s.P.toFixed(3)}
                      </span>
                    )}
                  </td>
                  <td {...cell(g, 'rank')}>{s?.rank ?? '—'}</td>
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
