// One measure compared across sources: a row per variant, one dot per source
// (its mean) with a whisker of ± one standard deviation where there is one.
// Sources keep their colour slot in every chart (baseline = slot 1).

import { useState } from 'react'
import type { Source } from '../pages/Compare'
import { METRICS, formatValue, metricTitle } from '../lib/metrics'

const W = 560
const M = { top: 8, right: 20, bottom: 30, left: 132 }
const SUB = 16 // height per source within a variant's band
const GAP = 12 // between variant bands

function niceMax(v: number): number {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v))
  for (const k of [1, 2, 2.5, 5, 10]) if (k * p >= v) return k * p
  return 10 * p
}

export function CompareChart({
  metric,
  sources,
  variants,
  variantLabel,
}: {
  metric: string
  sources: Source[]
  variants: string[]
  variantLabel: (v: string) => string
}) {
  const [hover, setHover] = useState<{ x: number; y: number; text: string } | null>(null)
  const band = sources.length * SUB + GAP
  const H = M.top + variants.length * band + M.bottom
  const iw = W - M.left - M.right

  let top = 0
  for (const s of sources)
    for (const v of s.variants.values()) {
      const st = v.measures[metric]
      if (st) top = Math.max(top, st.mean + (st.std ?? 0))
    }
  const info = METRICS[metric]
  // Percentages run to 100 at most; a whisker past an end is cut there.
  const max = info.unit === '%' && top <= 100 ? 100 : niceMax(top * 1.02)
  const x = (val: number) => M.left + (Math.min(max, Math.max(0, val)) / max) * iw
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max)

  return (
    <figure className="compare-chart">
      <figcaption>
        <strong>{metricTitle(metric)}</strong>
        <span className="muted small"> {info.better === 'higher' ? '↑ higher is better' : '↓ lower is better'}</span>
      </figcaption>
      <ul className="chart-legend">
        {sources.map((s, i) => (
          <li key={s.key}>
            <span className="swatch" style={{ background: `var(--series-${i + 1})` }} aria-hidden="true" />
            {s.label}
            {i === 0 && <span className="muted small"> (baseline)</span>}
          </li>
        ))}
      </ul>
      <div className="compare-chart-plot" onMouseLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${metricTitle(metric)} per variant and source`}>
          {ticks.map((t) => (
            <g key={t}>
              <line className="cc-grid" x1={x(t)} x2={x(t)} y1={M.top} y2={H - M.bottom} />
              <text className="cc-tick" x={x(t)} y={H - M.bottom + 16} textAnchor="middle">
                {Number.isInteger(t) ? t : t.toFixed(1)}
              </text>
            </g>
          ))}
          {variants.map((v, vi) => {
            const y0 = M.top + vi * band + GAP / 2
            const label = variantLabel(v)
            return (
              <g key={v}>
                {vi > 0 && <line className="cc-band" x1={8} x2={W - M.right} y1={y0 - GAP / 2} y2={y0 - GAP / 2} />}
                <text className="cc-label" x={M.left - 10} y={y0 + (sources.length * SUB) / 2} dy="0.32em" textAnchor="end">
                  <title>{label}</title>
                  {label.length > 20 ? `${label.slice(0, 19)}…` : label}
                </text>
                {sources.map((s, si) => {
                  const st = s.variants.get(v)?.measures[metric]
                  if (!st) return null
                  const y = y0 + si * SUB + SUB / 2
                  const color = `var(--series-${si + 1})`
                  const text = `${s.label} · ${label}: ${formatValue(metric, st.mean)}${
                    st.std != null ? ` ± ${formatValue(metric, st.std)}` : ''
                  }${st.n != null ? ` (${st.n} run${st.n === 1 ? '' : 's'})` : ''}`
                  return (
                    <g key={s.key}>
                      {st.std != null && st.std > 0 && (
                        <g className="cc-whisker" stroke={color}>
                          <line x1={x(st.mean - st.std)} x2={x(st.mean + st.std)} y1={y} y2={y} />
                          <line x1={x(st.mean - st.std)} x2={x(st.mean - st.std)} y1={y - 4} y2={y + 4} />
                          <line x1={x(st.mean + st.std)} x2={x(st.mean + st.std)} y1={y - 4} y2={y + 4} />
                        </g>
                      )}
                      <circle className="cc-dot" cx={x(st.mean)} cy={y} r={5} fill={color} />
                      <rect
                        className="cc-hit"
                        x={M.left}
                        y={y - SUB / 2}
                        width={iw}
                        height={SUB}
                        onMouseMove={(e) => {
                          const box = (e.currentTarget.ownerSVGElement!.parentElement as HTMLElement).getBoundingClientRect()
                          setHover({ x: e.clientX - box.left, y: e.clientY - box.top, text })
                        }}
                      />
                    </g>
                  )
                })}
              </g>
            )
          })}
        </svg>
        {hover && (
          <div className="cc-tooltip" style={{ left: hover.x + 12, top: hover.y + 12 }} role="status">
            {hover.text}
          </div>
        )}
      </div>
    </figure>
  )
}
