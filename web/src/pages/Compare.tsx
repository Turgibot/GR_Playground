import { useEffect, useState } from 'react'
import { get } from '../api/client'
import type { ExperimentResults, ExperimentSummary, Published, PublishedTable } from '../api/types'
import { useResource } from '../api/useResource'
import { LoadError, Loading, PageHeader } from '../components/Common'
import { CompareChart } from '../components/CompareChart'
import { PublishedResults } from '../components/Published'
import { usePersistentState } from '../hooks/usePersistentState'
import { useAppState } from '../appState'
import { METRIC_ORDER, METRICS, formatValue, metricTitle } from '../lib/metrics'

const METHODS = [
  { id: 'table', label: 'Side by side', description: 'Each measure per variant, one column per source.' },
  { id: 'delta', label: 'Difference from baseline', description: 'How much each source gains or loses against the baseline.' },
  { id: 'charts', label: 'Charts', description: 'Mean and standard deviation as dots and whiskers, per measure.' },
] as const

type MethodId = (typeof METHODS)[number]['id']

/** "<experiment>:paper" (what its paper reported) or "<experiment>:runs" (our runs of it). */
type SourceKey = string
type Kind = 'paper' | 'runs'

const sourceKey = (exp: string, kind: Kind): SourceKey => `${exp}:${kind}`
const parseKey = (key: SourceKey) => {
  const i = key.lastIndexOf(':')
  return { exp: key.slice(0, i), kind: key.slice(i + 1) as Kind }
}

export type Stat = { mean: number; std: number | null; n: number | null }

export type Source = {
  key: SourceKey
  exp: string
  kind: Kind
  label: string
  /** variant id → its label and measures */
  variants: Map<string, { label: string; measures: Record<string, Stat> }>
  /** Shown when the source has nothing to compare (no runs yet). */
  empty?: string
}

export function Compare() {
  const { experiments, experimentId } = useAppState()
  const ctx = experimentId ?? 'none'
  const [stored, setStored] = usePersistentState<SourceKey[] | null>(`compare.sources.${ctx}`, null)
  const [baseline, setBaseline] = usePersistentState<SourceKey | null>(`compare.baseline.${ctx}`, null)
  const [method, setMethod] = usePersistentState<MethodId>('compare.method', 'table')

  const list = experiments.data ?? []
  const byId = new Map(list.map((e) => [e.id, e]))
  const available = (key: SourceKey) => {
    const { exp, kind } = parseKey(key)
    const e = byId.get(exp)
    return !!e && (kind === 'runs' || e.published === 'numbers')
  }

  // Default: the loaded experiment's paper (as the baseline) and our runs of it. An experiment
  // built on a paper experiment's problems starts from that one's paper and runs instead.
  const loaded = experimentId ? byId.get(experimentId) : undefined
  const ref = loaded?.baseline ? byId.get(loaded.baseline) : loaded
  const defaults = loaded && ref
    ? [
        ...(ref.published === 'numbers' ? [sourceKey(ref.id, 'paper')] : []),
        sourceKey(ref.id, 'runs'),
        ...(ref !== loaded ? [sourceKey(loaded.id, 'runs')] : []),
      ]
    : []
  const chosen = experiments.data ? (stored ?? defaults).filter(available) : []
  const base = baseline && chosen.includes(baseline) ? baseline : (chosen[0] ?? null)

  const toggle = (key: SourceKey) =>
    setStored(chosen.includes(key) ? chosen.filter((k) => k !== key) : [...chosen, key])

  return (
    <article className="page">
      <PageHeader title="Compare">
        <p>
          Set our run results against what a paper reported, or against another experiment. The loaded
          experiment&apos;s paper is the default baseline.
        </p>
      </PageHeader>

      {experiments.loading && <Loading />}
      {experiments.error && <LoadError error={experiments.error} />}

      {experiments.data && (
        <form className="compare-form" onSubmit={(e) => e.preventDefault()}>
          <fieldset>
            <legend>Sources</legend>
            <div className="source-grid" role="group" aria-label="Sources to compare">
              {list.map((exp) => (
                <SourceRow key={exp.id} exp={exp} chosen={chosen} toggle={toggle} loaded={exp.id === experimentId} />
              ))}
            </div>
          </fieldset>

          <fieldset disabled={chosen.length < 2}>
            <legend>Baseline</legend>
            <select value={base ?? ''} onChange={(e) => setBaseline(e.target.value)} aria-label="Baseline source">
              {chosen.length === 0 && <option value="">Choose sources first</option>}
              {chosen.map((key) => (
                <option key={key} value={key}>
                  {sourceLabel(key)}
                </option>
              ))}
            </select>
          </fieldset>

          <fieldset>
            <legend>Method</legend>
            {METHODS.map((m) => (
              <label key={m.id} className="check">
                <input type="radio" name="method" checked={method === m.id} onChange={() => setMethod(m.id)} />
                <span>{m.label}</span>
                <span className="muted small">{m.description}</span>
              </label>
            ))}
          </fieldset>
        </form>
      )}

      {experiments.data && (
        <section aria-labelledby="comparison-title" aria-live="polite">
          <h2 id="comparison-title">Comparison</h2>
          {chosen.length < 2 ? (
            <div className="empty">
              <p>Select at least two sources.</p>
              {loaded?.published === 'figures' && (
                <p className="muted small">
                  The paper behind <code>{loaded.id}</code> reports its results only as figures, so there are no
                  numbers to compare with; what it reports is below.
                </p>
              )}
            </div>
          ) : (
            <ComparisonOutput keys={chosen} baseline={base!} method={method} />
          )}
        </section>
      )}

      {loaded?.published && <PaperSection id={loaded.id} />}
    </article>
  )
}

function sourceLabel(key: SourceKey): string {
  const { exp, kind } = parseKey(key)
  return kind === 'paper' ? `Reported in the paper (${exp})` : `Our runs (${exp})`
}

function SourceRow({
  exp,
  chosen,
  toggle,
  loaded,
}: {
  exp: ExperimentSummary
  chosen: SourceKey[]
  toggle: (k: SourceKey) => void
  loaded: boolean
}) {
  const paper = sourceKey(exp.id, 'paper')
  const runs = sourceKey(exp.id, 'runs')
  const paperNote = exp.published === 'figures' ? 'figures only' : exp.published ? null : 'none'
  return (
    <div className="source-row" data-loaded={loaded}>
      <div>
        <code>{exp.id}</code>
        {loaded && <span className="tag">loaded</span>}
        <span className="muted small source-title">{exp.title}</span>
      </div>
      <label className="check-inline">
        <input type="checkbox" checked={chosen.includes(paper)} disabled={!!paperNote} onChange={() => toggle(paper)} />
        Reported in the paper
        {paperNote && <span className="muted small"> ({paperNote})</span>}
      </label>
      <label className="check-inline">
        <input type="checkbox" checked={chosen.includes(runs)} onChange={() => toggle(runs)} />
        Our runs
      </label>
    </div>
  )
}

function PaperSection({ id }: { id: string }) {
  const published = useResource<Published>(`experiments/${id}/published`)
  return (
    <section aria-labelledby="paper-title">
      <details className="paper-details">
        <summary>
          <h2 id="paper-title">Reported in the paper</h2>
          <span className="muted small"> for {id}</span>
        </summary>
        {published.loading && <Loading />}
        {published.error && <LoadError error={published.error} />}
        {published.data && <PublishedResults published={published.data} />}
      </details>
    </section>
  )
}

/** The paper's table of measures (the one our results can be compared with), if it has one. */
function measuresTable(published: Published): PublishedTable | undefined {
  return published.tables?.find((t) => (t.kind ?? 'measures') === 'measures')
}

async function loadSource(key: SourceKey): Promise<Source> {
  const { exp, kind } = parseKey(key)
  const variants: Source['variants'] = new Map()
  if (kind === 'paper') {
    const table = measuresTable(await get<Published>(`experiments/${exp}/published`))
    for (const row of table?.rows ?? []) {
      const measures: Record<string, Stat> = {}
      for (const [m, v] of Object.entries(row.values)) measures[m] = { mean: v, std: null, n: null }
      variants.set(row.variant, { label: row.label, measures })
    }
    return { key, exp, kind, label: sourceLabel(key), variants }
  }
  const res = await get<ExperimentResults>(`experiments/${exp}/results`)
  for (const v of res.variants) variants.set(v.variant, { label: v.label, measures: v.measures })
  return { key, exp, kind, label: sourceLabel(key), variants, empty: res.variants.length === 0 ? 'no batch runs yet' : undefined }
}

function ComparisonOutput({ keys, baseline, method }: { keys: SourceKey[]; baseline: SourceKey; method: MethodId }) {
  const id = keys.join(',')
  const [result, setResult] = useState<{ id: string; sources: Source[] | null } | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all(id.split(',').map(loadSource))
      .then((sources) => !cancelled && setResult({ id, sources }))
      .catch(() => !cancelled && setResult({ id, sources: null }))
    return () => {
      cancelled = true
    }
  }, [id])

  if (result?.id !== id) return <Loading />
  if (result.sources === null) return <p className="notice notice-bad">Could not load the results to compare.</p>

  // Baseline first, then the others in the order chosen.
  const sources = [...result.sources].sort((a, b) => Number(b.key === baseline) - Number(a.key === baseline))
  const base = sources[0]
  const variantIds: string[] = []
  for (const s of sources) for (const v of s.variants.keys()) if (!variantIds.includes(v)) variantIds.push(v)
  const variantLabel = (v: string) => sources.find((s) => s.variants.has(v))!.variants.get(v)!.label
  const measures = METRIC_ORDER.filter((m) => sources.some((s) => [...s.variants.values()].some((v) => v.measures[m])))
  const multiExp = new Set(sources.map((s) => s.exp)).size > 1

  const empties = sources.filter((s) => s.empty)
  const notes = (
    <>
      {empties.length > 0 && (
        <p className="notice">
          {empties.map((s) => s.label).join(', ')}: no batch runs yet. Run{' '}
          <code>uv run python -m gr_server.tools.batch_runs</code> in <code>server/</code>.
        </p>
      )}
      {sources.some((s) => s.kind === 'paper') && sources.some((s) => s.kind === 'runs') && (
        <p className="muted small">
          The paper&apos;s numbers are means over all its problems; ours are means over every batch run so far (all
          seeds and repeats), ± their standard deviation.
        </p>
      )}
    </>
  )

  if (variantIds.length === 0) return notes

  if (method === 'charts') {
    if (sources.length > 3) {
      return (
        <p className="notice">Charts show up to three sources at a time; choose fewer, or use the tables.</p>
      )
    }
    return (
      <>
        {notes}
        <div className="compare-grid compare-charts">
          {measures.map((m) => (
            <CompareChart key={m} metric={m} sources={sources} variants={variantIds} variantLabel={variantLabel} />
          ))}
        </div>
      </>
    )
  }

  // A difference needs the baseline's value: leave out the measures it does not report.
  const baseHas = (m: string) => [...base.variants.values()].some((v) => v.measures[m])
  const shown = method === 'delta' ? measures.filter(baseHas) : measures
  const unreported = measures.filter((m) => !baseHas(m))

  return (
    <>
      {notes}
      {method === 'delta' && unreported.length > 0 && (
        <p className="muted small">
          Not shown, because the baseline does not report {unreported.length === 1 ? 'it' : 'them'}:{' '}
          {unreported.map(metricTitle).join(', ')}.
        </p>
      )}
      <div
        className="compare-grid"
        style={{ '--cmp-min': `${Math.max(380, 170 + 135 * sources.length)}px` } as React.CSSProperties}
      >
        {shown.map((m) => (
          <MeasureTable
            key={m}
            metric={m}
            sources={sources}
            base={base}
            variants={variantIds}
            variantLabel={variantLabel}
            delta={method === 'delta'}
            multiExp={multiExp}
          />
        ))}
      </div>
    </>
  )
}

function MeasureTable({
  metric,
  sources,
  base,
  variants,
  variantLabel,
  delta,
  multiExp,
}: {
  metric: string
  sources: Source[]
  base: Source
  variants: string[]
  variantLabel: (v: string) => string
  delta: boolean
  multiExp: boolean
}) {
  const info = METRICS[metric]
  return (
    <div className="table-block compare-measure">
      <h3 title={info.description}>
        {metricTitle(metric)}
        <span className="better">{info.better === 'higher' ? '↑ higher is better' : '↓ lower is better'}</span>
      </h3>
      <div className="table-scroll">
        <table className="data-table compare-table">
          <thead>
            <tr>
              <th scope="col">Variant</th>
              {sources.map((s) => (
                <th scope="col" key={s.key} className="num">
                  {s.kind === 'paper' ? 'Paper' : 'Our runs'}
                  {multiExp && <span className="better">{s.exp}</span>}
                  {s === base && <span className="better">baseline</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {variants.map((v) => {
              const b = base.variants.get(v)?.measures[metric]
              return (
                <tr key={v}>
                  <th scope="row">{variantLabel(v)}</th>
                  {sources.map((s) => {
                    const stat = s.variants.get(v)?.measures[metric]
                    if (!stat) return <td key={s.key} className="num muted">–</td>
                    if (delta && s !== base) return <DeltaCell key={s.key} metric={metric} stat={stat} base={b} />
                    return (
                      <td key={s.key} className="num">
                        {formatValue(metric, stat.mean)}
                        {stat.std != null && <span className="std"> ± {formatValue(metric, stat.std)}</span>}
                        {stat.n != null && <span className="n"> n={stat.n}</span>}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function DeltaCell({ metric, stat, base }: { metric: string; stat: Stat; base?: Stat }) {
  if (!base) return <td className="num muted">no baseline</td>
  const d = stat.mean - base.mean
  const better = METRICS[metric].better === 'higher' ? d > 0 : d < 0
  const same = Math.abs(d) < 1e-9
  const rel = base.mean !== 0 ? (d / Math.abs(base.mean)) * 100 : null
  const sign = d > 0 ? '+' : d < 0 ? '−' : '±'
  return (
    <td className="num delta" data-dir={same ? 'same' : better ? 'better' : 'worse'}>
      {sign}
      {formatValue(metric, Math.abs(d))}
      {rel != null && !same && (
        <span className="rel">
          {' '}
          ({sign}
          {Math.abs(rel).toFixed(0)}%)
        </span>
      )}
      <span className="delta-word">{same ? 'same' : better ? 'better' : 'worse'}</span>
    </td>
  )
}
