import { useEffect, useState } from 'react'
import { get } from '../api/client'
import type { RunSummary } from '../api/types'
import { LoadError, Loading, PageHeader } from '../components/Common'
import { usePersistentState } from '../hooks/usePersistentState'
import { useAppState } from '../appState'

const METHODS = [
  { id: 'table', label: 'Side by side', description: 'Every measure for every experiment in one table.' },
  { id: 'delta', label: 'Difference from baseline', description: 'How much each experiment gains or loses against the baseline, per measure.' },
  { id: 'charts', label: 'Charts', description: 'Bar charts per measure, baseline first.' },
] as const

type MethodId = (typeof METHODS)[number]['id']

export function Compare() {
  const { experiments } = useAppState()
  const [selected, setSelected] = usePersistentState<string[]>('compare.selected', [])
  const [baseline, setBaseline] = usePersistentState<string | null>('compare.baseline', null)
  const [method, setMethod] = usePersistentState<MethodId>('compare.method', 'table')

  // Drop stored ids that no longer exist.
  const known = new Set(experiments.data?.map((e) => e.id) ?? [])
  const chosen = experiments.data ? selected.filter((id) => known.has(id)) : []
  const base = baseline && chosen.includes(baseline) ? baseline : (chosen[0] ?? null)

  const toggle = (id: string) =>
    setSelected(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id])

  return (
    <article className="page">
      <PageHeader title="Compare">
        <p>Choose two or more experiments, which one is the baseline, and how to compare them.</p>
      </PageHeader>

      {experiments.loading && <Loading />}
      {experiments.error && <LoadError error={experiments.error} />}

      {experiments.data && (
        <form className="compare-form" onSubmit={(e) => e.preventDefault()}>
          <fieldset>
            <legend>Experiments</legend>
            {experiments.data.map((exp) => (
              <label key={exp.id} className="check">
                <input type="checkbox" checked={chosen.includes(exp.id)} onChange={() => toggle(exp.id)} />
                <code>{exp.id}</code>
                <span className="muted small">{exp.title}</span>
              </label>
            ))}
          </fieldset>

          <fieldset disabled={chosen.length < 2}>
            <legend>Baseline</legend>
            <select value={base ?? ''} onChange={(e) => setBaseline(e.target.value)} aria-label="Baseline experiment">
              {chosen.length === 0 && <option value="">Choose experiments first</option>}
              {chosen.map((id) => (
                <option key={id} value={id}>
                  {id}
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
              <p>Select at least two experiments.</p>
            </div>
          ) : (
            <ComparisonOutput ids={chosen} baseline={base!} />
          )}
        </section>
      )}
    </article>
  )
}

function ComparisonOutput({ ids, baseline }: { ids: string[]; baseline: string }) {
  const key = ids.join(',')
  const [result, setResult] = useState<{ key: string; runs: Record<string, RunSummary[]> | null } | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all(key.split(',').map((id) => get<RunSummary[]>(`experiments/${id}/runs`).then((r) => [id, r] as const)))
      .then((pairs) => !cancelled && setResult({ key, runs: Object.fromEntries(pairs) }))
      .catch(() => !cancelled && setResult({ key, runs: null }))
    return () => {
      cancelled = true
    }
  }, [key])

  if (result?.key !== key) return <Loading />
  const runs = result.runs
  const failed = runs === null

  if (failed) return <p className="notice notice-bad">Could not load run results.</p>

  const missing = ids.filter((id) => runs[id].length === 0)
  if (missing.length > 0) {
    return (
      <div className="empty">
        <p>Nothing to compare yet.</p>
        <p className="muted small">
          Comparisons use our own run results, and these experiments have none:{' '}
          {missing.map((id, i) => (
            <span key={id}>
              {i > 0 && ', '}
              <code>{id}</code>
            </span>
          ))}
          . The papers' published numbers are on the Results page.
        </p>
      </div>
    )
  }

  // Run-result comparison is built together with the experiment runner.
  return (
    <p className="muted">
      Comparing {ids.length} experiments against <code>{baseline}</code>. Comparison views are not
      built yet.
    </p>
  )
}
