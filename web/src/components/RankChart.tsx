// The rank of the true goal after each observation, drawn so the shaded area IS
// the AUC measure: one unit-wide column per observation, as tall as the rank
// (rank 1 at the bottom). The dashed frame is the worst case (always ranked last).

import { useState } from 'react'

type Props = {
  ranks: number[]
  nGoals: number
  /** Goal ranked first after each observation (same length as ranks). */
  firsts: (string | undefined)[]
  trueGoal: string
  /** Observation the debugger is at (1-based), highlighted. */
  current?: number
}

const W = 640
const H = 220
const M = { top: 14, right: 16, bottom: 34, left: 44 }

export function RankChart({ ranks, nGoals, firsts, trueGoal, current }: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const n = ranks.length
  if (n === 0) return null
  const iw = W - M.left - M.right
  const ih = H - M.top - M.bottom
  const x = (i: number) => M.left + (i / n) * iw // column i spans [i, i+1)
  const y = (r: number) => M.top + ih - (r / nGoals) * ih

  // Step outline of the area: up and across each column.
  let d = `M${x(0)},${y(0)}`
  ranks.forEach((r, i) => (d += ` L${x(i)},${y(r)} L${x(i + 1)},${y(r)}`))
  const area = `${d} L${x(n)},${y(0)} Z`
  const line = d.replace(/^M[^L]+L/, 'M') // without the rise from the baseline

  const sum = ranks.reduce((a, b) => a + b, 0)
  const auc = sum / (nGoals * n)

  return (
    <figure className="rank-chart">
      <figcaption>
        <strong>Area under the rank curve</strong>
        <span className="muted small">
          Σ ranks = {sum} of a worst case {nGoals} × {n} = {nGoals * n} → normalized AUC {auc.toFixed(2)}, so 1 − AUC ={' '}
          {((1 - auc) * 100).toFixed(0)}%. Smaller area is better.
        </span>
      </figcaption>
      <div className="rank-chart-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Rank of the true goal ${trueGoal} after each observation`}>
          {/* recessive grid: one line per rank */}
          {Array.from({ length: nGoals }, (_, k) => k + 1).map((r) => (
            <g key={r}>
              <line className="rc-grid" x1={M.left} x2={M.left + iw} y1={y(r)} y2={y(r)} />
              <text className="rc-tick" x={M.left - 8} y={y(r)} dy="0.32em" textAnchor="end">
                {r}
              </text>
            </g>
          ))}
          <rect className="rc-worst" x={M.left} y={y(nGoals)} width={iw} height={ih} />
          <path className="rc-area" d={area} />
          {current !== undefined && current >= 1 && current <= n && (
            <rect className="rc-current" x={x(current - 1)} y={M.top} width={iw / n} height={ih} />
          )}
          <path className="rc-line" d={line} />
          <line className="rc-axis" x1={M.left} x2={M.left + iw} y1={y(0)} y2={y(0)} />
          {ranks.map((_, i) => (
            <text key={i} className="rc-tick" x={x(i + 0.5)} y={y(0) + 16} textAnchor="middle">
              {i + 1}
            </text>
          ))}
          <text className="rc-label" x={M.left + iw / 2} y={H - 2} textAnchor="middle">
            observation
          </text>
          <text className="rc-label" transform={`translate(12 ${M.top + ih / 2}) rotate(-90)`} textAnchor="middle">
            rank (1 = best)
          </text>
          {hover !== null && <circle className="rc-dot" cx={x(hover + 0.5)} cy={y(ranks[hover])} r={5} />}
          {/* hit targets: whole columns, bigger than the marks */}
          {ranks.map((_, i) => (
            <rect
              key={i}
              className="rc-hit"
              x={x(i)}
              y={M.top}
              width={iw / n}
              height={ih}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover((h) => (h === i ? null : h))}
            />
          ))}
        </svg>
        {hover !== null && (
          <div
            className="rc-tooltip"
            style={{ left: `${(x(hover + 0.5) / W) * 100}%`, top: `${(y(ranks[hover]) / H) * 100}%` }}
          >
            <div>Observation {hover + 1}</div>
            <div>
              {trueGoal} at rank <strong>{ranks[hover]}</strong>
            </div>
            {firsts[hover] && (
              <div className="muted">
                Ranked first: <strong>{firsts[hover]}</strong>
              </div>
            )}
          </div>
        )}
      </div>
    </figure>
  )
}
