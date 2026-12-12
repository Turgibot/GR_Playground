import { useEffect, useState } from 'react'
import { ApiError, get } from '../api/client'
import type { Experiment, ExperimentResults, MeanStd } from '../api/types'
import { useResource } from '../api/useResource'
import { LoadError, Loading, NoExperimentLoaded, PageHeader } from '../components/Common'
import { useAppState } from '../appState'
import { hrefFor } from '../hooks/useRoute'
import { readPersistent, writePersistent } from '../hooks/usePersistentState'
import { METRIC_ORDER, METRICS, formatValue, metricTitle } from '../lib/metrics'

type Variant = ExperimentResults['variants'][number]
type Batch = ExperimentResults['batches'][number]

const REFRESH_MS = 30_000

export function Results() {
  const { experimentId } = useAppState()

  return (
    <article className="page">
      {experimentId ? (
        <ResultsFor key={experimentId} id={experimentId} />
      ) : (
        <>
          <PageHeader title="Results" />
          <NoExperimentLoaded />
        </>
      )}
    </article>
  )
}

/** The results, fetched again every REFRESH_MS while a batch is still running. */
function useResults(id: string) {
  const [state, setState] = useState<{ data: ExperimentResults | null; error: ApiError | null; at: number }>({
    data: null,
    error: null,
    at: 0,
  })
  const running = state.data?.batches.some((b) => !b.finished) ?? false

  useEffect(() => {
    let cancelled = false
    const load = () =>
      get<ExperimentResults>(`experiments/${id}/results`).then(
        (data) => !cancelled && setState({ data, error: null, at: Date.now() }),
        (err: unknown) =>
          !cancelled &&
          setState((s) => ({ ...s, error: err instanceof ApiError ? err : new ApiError(String(err), null) })),
      )
    if (state.at === 0) load()
    const timer = running ? setInterval(load, REFRESH_MS) : undefined
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [id, running, state.at])

  return { ...state, running }
}

function ResultsFor({ id }: { id: string }) {
  const exp = useResource<Experiment>(`experiments/${id}`)
  const results = useResults(id)
  const data = results.data

  return (
    <>
      <PageHeader eyebrow={id} title={exp.data ? exp.data.title : 'Results'}>
        <p>
          The experiment&apos;s batch runs: every problem under every variant, with several seeds and repeats,
          averaged per variant. To set them against what the paper reported, use{' '}
          <a href={hrefFor('compare')}>Compare</a>.
        </p>
      </PageHeader>

      {!data && !results.error && <Loading />}
      {results.error && <LoadError error={results.error} />}
      {data && data.batches.length === 0 && data.runs.length === 0 && (
        <div className="empty">
          <p>No runs yet.</p>
          <p className="muted small">
            Run every problem and variant with <code>uv run python -m gr_server.tools.batch_runs</code> (in{' '}
            <code>server/</code>), or single problems from the Simulation page.
          </p>
        </div>
      )}
      {data?.batches.map((b) => <BatchStatus key={b.batch} batch={b} running={results.running} />)}
      {data && data.variants.length > 0 && <BatchResults results={data} />}
      {data && data.runs.length > 0 && <SingleRuns id={id} results={data} />}
    </>
  )
}

function BatchStatus({ batch, running }: { batch: Batch; running: boolean }) {
  const share = batch.runs_total ? batch.runs_done / batch.runs_total : 0
  const s = batch.settings
  return (
    <section className="batch-status" aria-label={`Batch ${batch.batch}`}>
      <div className="batch-head">
        <h2>
          Batch <code>{batch.batch}</code>
        </h2>
        <span className="muted small">
          {batch.finished ? `finished ${new Date(batch.finished).toLocaleString()}` : running ? 'running · refreshes every 30 s' : 'not finished'}
        </span>
      </div>
      <p className="small">
        Seeds {batch.seeds.join(', ')} × {batch.repeats} repeats × {batch.variants.length} variants × {batch.problems}{' '}
        problems: <strong>{batch.runs_done.toLocaleString()}</strong> of {batch.runs_total.toLocaleString()} runs (
        {(share * 100).toFixed(1)}%).
      </p>
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}>
        <span style={{ width: `${share * 100}%` }} />
      </div>
      <p className="muted small">
        Planner {s.planner}, {s.planner_time_limit} s per call · observations {s.observation_sampling} · cost{' '}
        {s.cost}
        {s.prune_angle != null && ` · prune angle ${s.prune_angle}°`}
        {batch.started && ` · started ${new Date(batch.started).toLocaleString()}`}
        {batch.git_commit && ` · code ${batch.git_commit.slice(0, 7)}`}
      </p>
    </section>
  )
}

function BatchResults({ results }: { results: ExperimentResults }) {
  const measures = METRIC_ORDER.filter((m) => results.variants.some((v) => v.measures[m]))
  const anyComplete = results.variants.some((v) => v.passes.some((p) => p.complete))

  return (
    <>
      <section aria-labelledby="variants-title">
        <h2 id="variants-title">By variant</h2>
        <p className="muted small">
          Mean ± sample standard deviation over every batch run of the variant (all seeds and repeats). The spread is
          between problems as much as between runs: problems differ a lot.
        </p>
        <VariantTable variants={results.variants} measures={measures} />
      </section>

      <section aria-labelledby="passes-title">
        <h2 id="passes-title">From pass to pass</h2>
        <p className="muted small">
          A pass is every problem run once, with one seed. If the experiment reproduces, its per-variant means barely
          move from pass to pass. Each cell is the mean of the pass means ± their standard deviation, and below it the
          lowest and highest pass mean.
        </p>
        {anyComplete ? (
          <PassTable variants={results.variants} measures={measures} />
        ) : (
          <p className="empty">No pass is complete yet.</p>
        )}
      </section>

      <section aria-labelledby="seeds-title">
        <details className="runs-details">
          <summary>
            <h2 id="seeds-title">By seed</h2>
          </summary>
          <SeedTable variants={results.variants} measures={measures} />
        </details>
      </section>
    </>
  )
}

function columnStats(variants: Variant[], measures: string[], pick: (v: Variant, m: string) => number | undefined) {
  return Object.fromEntries(
    measures.map((m) => {
      const vals = variants.map((v) => pick(v, m)).filter((x): x is number => x !== undefined)
      const best = METRICS[m].better === 'higher' ? Math.max(...vals) : Math.min(...vals)
      return [m, { max: Math.max(...vals), best }]
    }),
  )
}

function MeasureHeads({ measures }: { measures: string[] }) {
  return (
    <>
      {measures.map((m) => (
        <th scope="col" key={m} className="num" title={METRICS[m].description}>
          {metricTitle(m)}
          <span className="better">{METRICS[m].better === 'higher' ? '↑ better' : '↓ better'}</span>
        </th>
      ))}
    </>
  )
}

function VariantTable({ variants, measures }: { variants: Variant[]; measures: string[] }) {
  const stats = columnStats(variants, measures, (v, m) => v.measures[m]?.mean)
  const markBest = variants.length > 1
  return (
    <div className="table-scroll">
      <table className="data-table results-table">
        <thead>
          <tr>
            <th scope="col">Variant</th>
            <th scope="col" className="num narrow">
              Runs
              <span className="better">problems</span>
            </th>
            <MeasureHeads measures={measures} />
          </tr>
        </thead>
        <tbody>
          {variants.map((v) => (
            <tr key={v.variant}>
              <th scope="row">{v.label}</th>
              <td className="num narrow">
                {v.runs.toLocaleString()}
                <span className="better">{v.problems}</span>
              </td>
              {measures.map((m) => (
                <StatCell
                  key={m}
                  metric={m}
                  stat={v.measures[m]}
                  max={stats[m].max}
                  best={markBest && v.measures[m]?.mean === stats[m].best}
                />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PassTable({ variants, measures }: { variants: Variant[]; measures: string[] }) {
  return (
    <div className="table-scroll">
      <table className="data-table results-table">
        <thead>
          <tr>
            <th scope="col">Variant</th>
            <th scope="col" className="num narrow">
              Passes
              <span className="better">complete</span>
            </th>
            <MeasureHeads measures={measures} />
          </tr>
        </thead>
        <tbody>
          {variants.map((v) => {
            const complete = v.passes.filter((p) => p.complete).length
            return (
              <tr key={v.variant}>
                <th scope="row">{v.label}</th>
                <td className="num narrow">
                  {complete}
                  <span className="better">of {v.passes.length}</span>
                </td>
                {measures.map((m) => {
                  const s = v.pass_spread[m]
                  if (!s) return <td key={m} className="num muted">–</td>
                  return (
                    <td key={m} className="num pass-cell">
                      {formatValue(m, s.mean)}
                      {s.std != null && <span className="std"> ± {formatValue(m, s.std)}</span>}
                      <span className="range">
                        {formatValue(m, s.min)} – {formatValue(m, s.max)}
                      </span>
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function SeedTable({ variants, measures }: { variants: Variant[]; measures: string[] }) {
  return (
    <div className="table-scroll">
      <table className="data-table results-table">
        <thead>
          <tr>
            <th scope="col">Variant</th>
            <th scope="col" className="num narrow">
              Seed
              <span className="better">runs</span>
            </th>
            <MeasureHeads measures={measures} />
          </tr>
        </thead>
        <tbody>
          {variants.flatMap((v) =>
            v.seeds.map((s, i) => (
              <tr key={`${v.variant}-${s.seed}`} data-group-start={i === 0}>
                <th scope="row">{i === 0 ? v.label : ''}</th>
                <td className="num narrow">
                  {s.seed}
                  <span className="better">{s.runs.toLocaleString()}</span>
                </td>
                {measures.map((m) => {
                  const st = s.measures[m]
                  return (
                    <td key={m} className="num pass-cell">
                      {st ? formatValue(m, st.mean) : '–'}
                      {st?.std != null && <span className="std"> ± {formatValue(m, st.std)}</span>}
                    </td>
                  )
                })}
              </tr>
            )),
          )}
        </tbody>
      </table>
    </div>
  )
}

/** Mean ± std in a table cell, with an in-cell bar scaled to the column's largest mean. */
function StatCell({ metric, stat, max, best }: { metric: string; stat?: MeanStd | null; max: number; best?: boolean }) {
  if (!stat) return <td className="num muted">–</td>
  return (
    <td className="num" data-best={best ?? false}>
      <span className="bar-track" aria-hidden="true">
        <span className="bar" style={{ width: `${max > 0 ? (stat.mean / max) * 100 : 0}%` }} />
      </span>
      <span className="value">
        {formatValue(metric, stat.mean)}
        {best && <span className="sr-only"> (best)</span>}
      </span>
      {stat.std != null && <span className="std"> ± {formatValue(metric, stat.std)}</span>}
    </td>
  )
}

function SingleRuns({ id, results }: { id: string; results: ExperimentResults }) {
  const measures = METRIC_ORDER.filter((m) => results.runs.some((r) => r.values[m] !== undefined))
  const runs = [...results.runs].sort(
    (a, b) =>
      a.problem.localeCompare(b.problem, undefined, { numeric: true }) || (a.created ?? '').localeCompare(b.created ?? ''),
  )

  const open = (problem: string, runId: string) => {
    writePersistent(`simulation.problem.${id}`, problem)
    writePersistent(`simulation.run.${id}`, {
      ...readPersistent<Record<string, string>>(`simulation.run.${id}`, {}),
      [problem]: runId,
    })
    location.hash = hrefFor('simulation')
  }

  return (
    <section aria-labelledby="runs-title">
      <details className="runs-details">
        <summary>
          <h2 id="runs-title">Single runs ({results.runs.length})</h2>
        </summary>
        <p className="muted small">Runs started from the Simulation page. They have a trace to step through, and are not in the means above.</p>
        <div className="table-scroll">
          <table className="data-table runs-table">
            <thead>
              <tr>
                <th scope="col">Problem</th>
                <th scope="col">Variant</th>
                {measures.map((m) => (
                  <th scope="col" key={m} className="num">
                    {metricTitle(m)}
                  </th>
                ))}
                <th scope="col">Started</th>
                <th scope="col">
                  <span className="sr-only">Open</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>{r.problem}</td>
                  <td>{r.variant}</td>
                  {measures.map((m) => (
                    <td key={m} className="num">
                      {r.values[m] === undefined ? '–' : formatValue(m, r.values[m])}
                    </td>
                  ))}
                  <td className="muted small">{r.created ? new Date(r.created).toLocaleString() : ''}</td>
                  <td>
                    <button type="button" className="link-button" onClick={() => open(r.problem, r.id)}>
                      Open in Simulation
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}
