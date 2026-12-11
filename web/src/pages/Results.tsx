import type { Experiment, Published, PublishedTable, RunSummary } from '../api/types'
import { useResource } from '../api/useResource'
import { LoadError, Loading, NoExperimentLoaded, PageHeader } from '../components/Common'
import { useAppState } from '../appState'

export function Results() {
  const { experimentId } = useAppState()

  return (
    <article className="page">
      {experimentId ? (
        <ResultsFor id={experimentId} />
      ) : (
        <>
          <PageHeader title="Results" />
          <NoExperimentLoaded />
        </>
      )}
    </article>
  )
}

function ResultsFor({ id }: { id: string }) {
  const exp = useResource<Experiment>(`experiments/${id}`)
  const published = useResource<Published>(`experiments/${id}/published`)
  const runs = useResource<RunSummary[]>(`experiments/${id}/runs`)

  return (
    <>
      <PageHeader eyebrow={id} title={exp.data ? exp.data.title : 'Results'}>
        {exp.data?.paper && (
          <p>
            {exp.data.paper.authors}, {exp.data.paper.venue} {exp.data.paper.year}
          </p>
        )}
      </PageHeader>

      <section aria-labelledby="published-title">
        <h2 id="published-title">Reported in the paper</h2>
        {published.loading && <Loading />}
        {published.error?.status === 404 && (
          <p className="muted">This experiment has no published results.</p>
        )}
        {published.error && published.error.status !== 404 && <LoadError error={published.error} />}
        {published.data && <PublishedResults published={published.data} />}
      </section>

      <section aria-labelledby="runs-title">
        <h2 id="runs-title">Our runs</h2>
        {runs.loading && <Loading />}
        {runs.error && <LoadError error={runs.error} />}
        {runs.data?.length === 0 && (
          <div className="empty">
            <p>No runs yet.</p>
            <p className="muted small">
              Running experiments (step by step and in full play mode) is the next part to be
              built. Its results will appear here.
            </p>
          </div>
        )}
        {runs.data && runs.data.length > 0 && (
          <ul>
            {runs.data.map((r) => (
              <li key={r.id}>{r.label ?? r.id}</li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

function PublishedResults({ published }: { published: Published }) {
  return (
    <>
      <p className="muted small">
        Source: {published.source}. {published.note}
      </p>

      {published.tables?.map((t) => <PublishedTableView key={t.id} table={t} />)}

      {published.figures && published.figures.length > 0 && (
        <>
          <h3>Figures in the paper</h3>
          <ul className="plain-list">
            {published.figures.map((f) => (
              <li key={f.ref}>
                <strong>{f.ref}.</strong> {f.caption}
              </li>
            ))}
          </ul>
        </>
      )}

      <h3>Key findings</h3>
      <ul>
        {published.findings.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
    </>
  )
}

/** Table with an in-cell bar per value (scaled to the column max) and the best value per column marked. */
function PublishedTableView({ table }: { table: PublishedTable }) {
  const stats = Object.fromEntries(
    table.columns.map((c) => {
      const vals = table.rows.map((r) => r.values[c.key]).filter((v) => typeof v === 'number')
      const best = c.better === 'higher' ? Math.max(...vals) : Math.min(...vals)
      return [c.key, { max: Math.max(...vals), best }]
    }),
  )

  return (
    <div className="table-block">
      <h3>{table.title}</h3>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Variant</th>
              {table.columns.map((c) => (
                <th scope="col" key={c.key} className="num">
                  {c.label}
                  <span className="better">{c.better === 'higher' ? '↑ better' : '↓ better'}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={row.variant}>
                <th scope="row">{row.label}</th>
                {table.columns.map((c) => {
                  const v = row.values[c.key]
                  if (typeof v !== 'number') return <td key={c.key} className="num muted">–</td>
                  const { max, best } = stats[c.key]
                  const isBest = v === best
                  return (
                    <td key={c.key} className="num" data-best={isBest}>
                      <span className="bar-track" aria-hidden="true">
                        <span className="bar" style={{ width: `${max > 0 ? (v / max) * 100 : 0}%` }} />
                      </span>
                      <span className="value">
                        {v.toFixed(2)}
                        {isBest && <span className="sr-only"> (best)</span>}
                      </span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
