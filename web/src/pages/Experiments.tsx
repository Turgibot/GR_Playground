import type { Experiment } from '../api/types'
import { useResource } from '../api/useResource'
import { LoadError, Loading, PageHeader } from '../components/Common'
import { METRICS } from '../lib/metrics'
import { useAppState } from '../appState'

export function Experiments() {
  const { experiments, experimentId, loadExperiment } = useAppState()

  return (
    <article className="page">
      <PageHeader title="Experiments">
        <p>Load an experiment to see its setup here and its results under Results.</p>
      </PageHeader>

      {experiments.loading && <Loading />}
      {experiments.error && <LoadError error={experiments.error} />}

      {experiments.data && (
        <div className="card-grid two" role="list">
          {experiments.data.map((exp) => {
            const loaded = exp.id === experimentId
            return (
              <div className="card experiment-card" data-loaded={loaded} role="listitem" key={exp.id}>
                <div className="card-top">
                  <code className="tag">{exp.id}</code>
                  <span className="muted small">
                    {exp.kind === 'paper' ? `Paper · ${exp.year}` : 'Custom'}
                  </span>
                </div>
                <h3>{exp.title}</h3>
                <p>{exp.summary}</p>
                <button
                  type="button"
                  className={loaded ? 'button button-quiet' : 'button'}
                  onClick={() => loadExperiment(loaded ? null : exp.id)}
                  aria-pressed={loaded}
                >
                  {loaded ? 'Loaded · unload' : 'Load'}
                </button>
              </div>
            )
          })}
        </div>
      )}

      {experimentId && <ExperimentDetails id={experimentId} />}
    </article>
  )
}

function ExperimentDetails({ id }: { id: string }) {
  const { data: exp, error, loading } = useResource<Experiment>(`experiments/${id}`)
  if (loading) return <Loading />
  if (error) return <LoadError error={error} />
  if (!exp) return null

  return (
    <section aria-labelledby="details-title">
      <h2 id="details-title">
        Setup of <code>{exp.id}</code>
      </h2>

      {exp.paper && (
        <p className="citation">
          {exp.paper.authors}. <cite>{exp.paper.title}</cite>. {exp.paper.venue}, {exp.paper.year}.
          {exp.paper.section && <span className="muted"> {exp.paper.section}.</span>}
        </p>
      )}

      <dl className="facts">
        <dt>Environment</dt>
        <dd>
          {exp.environment.name}. {exp.environment.robot}.
          {exp.environment.notes && <> {exp.environment.notes}</>}
        </dd>

        <dt>Goals</dt>
        <dd>
          {exp.goals.count} candidate goals. {exp.goals.description}
        </dd>

        <dt>Start</dt>
        <dd>{exp.start}</dd>

        <dt>Problems</dt>
        <dd>
          {exp.problems.count}. {exp.problems.description}
        </dd>

        <dt>Recognizer</dt>
        <dd>
          {exp.recognizer.algorithm}. Planner: {exp.recognizer.planner}. Cost: {exp.recognizer.cost}.
          <div className="formula small">{exp.recognizer.score}</div>
        </dd>

        <dt>Variants compared</dt>
        <dd>
          <ul>
            {exp.recognizer.variants.map((v) => (
              <li key={v.id}>{v.label}</li>
            ))}
          </ul>
        </dd>

        <dt>Measures</dt>
        <dd>
          <ul>
            {exp.metrics.map((m) => (
              <li key={m}>
                <strong>{METRICS[m]?.label ?? m}</strong>
                {METRICS[m] && <span className="muted">: {METRICS[m].description}</span>}
              </li>
            ))}
          </ul>
        </dd>

        {exp.unknowns && exp.unknowns.length > 0 && (
          <>
            <dt>Not given in the paper</dt>
            <dd>
              <ul>
                {exp.unknowns.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            </dd>
          </>
        )}
      </dl>
    </section>
  )
}
