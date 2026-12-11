import { lazy, Suspense } from 'react'
import { isLive } from '../api/client'
import type { Experiment, GoalSet, SceneGeometry } from '../api/types'
import { useResource } from '../api/useResource'
import { useAppState } from '../appState'
import { LoadError, Loading, NoExperimentLoaded, PageHeader } from '../components/Common'
import { PlayIcon, ResetIcon, StepIcon } from '../components/Icons'

const SceneView = lazy(() => import('../components/SceneView'))

// The step / play controls are placeholders until the simulation engine exists.
export function Simulation() {
  const { experimentId } = useAppState()

  return (
    <article className="page page-wide">
      {experimentId ? (
        <SimulationFor id={experimentId} />
      ) : (
        <>
          <PageHeader title="Simulation" />
          <NoExperimentLoaded />
        </>
      )}
    </article>
  )
}

function SimulationFor({ id }: { id: string }) {
  const exp = useResource<Experiment>(`experiments/${id}`)
  const sceneId = exp.data?.config?.scene ?? null
  const goalsetId = exp.data?.config?.goalset ?? null
  const goalset = useResource<GoalSet>(sceneId && goalsetId ? `scenes/${sceneId}/goalsets/${goalsetId}` : null)
  // Scene meshes are served live only (their license forbids redistribution).
  const geometry = useResource<SceneGeometry>(isLive && sceneId ? `live/scenes/${sceneId}/geometry` : null)

  return (
    <>
      <PageHeader eyebrow={`Simulation · ${id}`} title={exp.data ? exp.data.title : 'Simulation'} />
      {exp.loading && <Loading />}
      {exp.error && <LoadError error={exp.error} />}

      <div className="sim-toolbar" role="toolbar" aria-label="Simulation controls">
        <button type="button" className="button button-quiet" disabled>
          <ResetIcon /> Reset
        </button>
        <button type="button" className="button button-quiet" disabled>
          <StepIcon /> Step
        </button>
        <button type="button" className="button" disabled>
          <PlayIcon /> Play
        </button>
        <label className="sim-speed">
          Speed
          <select disabled defaultValue="1">
            <option value="0.5">0.5×</option>
            <option value="1">1×</option>
            <option value="2">2×</option>
            <option value="4">4×</option>
          </select>
        </label>
        <span className="sim-status muted small">Running is not built yet</span>
      </div>

      <div className="sim-viewport" data-has-scene={Boolean(geometry.data)}>
        {exp.data && !sceneId && <Empty title="This experiment has no scene configured yet." />}
        {sceneId && !isLive && (
          <Empty
            title="The 3D scene is available in the live app only."
            detail="The scene's meshes come from OMPL.app, whose license does not allow redistributing them."
          />
        )}
        {geometry.loading && <Empty title="Loading the scene…" />}
        {geometry.error && <LoadError error={geometry.error} />}
        {geometry.data && (
          <Suspense fallback={<Empty title="Loading the 3D viewer…" />}>
            <SceneView geometry={geometry.data} goalset={goalset.data} />
          </Suspense>
        )}
      </div>

      {goalset.data && <GoalTable goalset={goalset.data} />}
      {goalset.error && <LoadError error={goalset.error} />}
    </>
  )
}

function Empty({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="empty-inline">
      <p>{title}</p>
      {detail && <p className="muted small">{detail}</p>}
    </div>
  )
}

function GoalTable({ goalset }: { goalset: GoalSet }) {
  const rows = [{ ...goalset.start, note: 'Start' }, ...goalset.goals]
  return (
    <section aria-labelledby="goalset-title" className="goalset">
      <h2 id="goalset-title">Start and goals</h2>
      <p className="muted small">
        {goalset.title} <code>{goalset.id}</code>
      </p>
      <div className="table-scroll">
        <table className="data-table compact">
          <thead>
            <tr>
              <th scope="col">Label</th>
              <th scope="col" className="num">x</th>
              <th scope="col" className="num">y</th>
              <th scope="col" className="num">z</th>
              <th scope="col">Note</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                {r.pose.slice(0, 3).map((v, i) => (
                  <td key={i} className="num">
                    {v.toFixed(2)}
                  </td>
                ))}
                <td className="muted">{r.note ?? ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {goalset.provenance && (
        <details className="provenance">
          <summary>How these were estimated</summary>
          <ul>
            {goalset.provenance.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
