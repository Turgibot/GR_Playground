import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { ApiError, isLive, post } from '../api/client'
import type {
  Algorithm,
  Experiment,
  GoalSet,
  ProblemDetail,
  ProblemList,
  PseudoLine,
  RunDetail,
  RunResult,
  SceneGeometry,
  StoredGoalSet,
} from '../api/types'
import { useResource } from '../api/useResource'
import { useAppState } from '../appState'
import { LoadError, Loading, NoExperimentLoaded, PageHeader } from '../components/Common'
import { CodePanel, RunResultStrip, VariablesPanel } from '../components/Debugger'
import { ContinueIcon, PauseIcon, PlayIcon, ResetIcon, StepBackIcon, StepIcon, StopIcon } from '../components/Icons'
import type { Track } from '../components/SceneView'
import { type Mode, useDebugger, useFocus } from '../hooks/useDebugger'
import { usePersistentState } from '../hooks/usePersistentState'
import { rankingsFromSnapshots } from '../lib/trace'
import { useRun, useRunList } from '../hooks/useRun'

const SceneView = lazy(() => import('../components/SceneView'))

const SPEEDS = [0.5, 1, 2, 4, 16]
const NO_LINES: PseudoLine[] = []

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
  const goalset = useResource<StoredGoalSet>(sceneId && goalsetId ? `scenes/${sceneId}/goalsets/${goalsetId}` : null)
  // Scene meshes are served live only (their license forbids redistribution).
  const geometry = useResource<SceneGeometry>(isLive && sceneId ? `live/scenes/${sceneId}/geometry` : null)

  const hasObservations = Boolean(exp.data?.config?.observations)
  const problems = useResource<ProblemList>(hasObservations ? `experiments/${id}/problems` : null)
  const algorithm = useResource<Algorithm>(hasObservations ? `experiments/${id}/algorithm` : null)
  const [storedProblem, setProblem] = usePersistentState<string | null>(`simulation.problem.${id}`, null)
  const problemId =
    problems.data?.problems.find((p) => p.id === storedProblem)?.id ?? problems.data?.problems[0]?.id ?? null
  const detail = useResource<ProblemDetail>(problemId ? `experiments/${id}/problems/${problemId}` : null)
  // In a point set every point is a start: the problem names its own.
  const problemStart = detail.data?.problem.start ?? null
  const sceneGoalset = useMemo(() => goalsetFor(goalset.data, problemStart), [goalset.data, problemStart])
  const track = useMemo<Track | null>(() => {
    if (!detail.data) return null
    const { problem, observations } = detail.data
    return {
      goal: problem.goal,
      path: problem.path,
      observations,
      via: problem.via ? { decoy: problem.via.decoy, pose: problem.via.pose } : undefined,
    }
  }, [detail.data])

  // ---- runs ----
  const [created, setCreated] = useState<string | null>(null)
  const [chosen, setChosen] = usePersistentState<Record<string, string>>(`simulation.run.${id}`, {})
  const [optionChoice, setOptionChoice] = usePersistentState<Record<string, string>>(`simulation.options.${id}`, {})
  const options = useMemo(() => {
    const out: Record<string, string> = {}
    for (const [key, opts] of Object.entries(algorithm.data?.options ?? {})) {
      const chosen = optionChoice[key]
      out[key] = opts.some((o) => o.id === chosen) ? chosen : String(algorithm.data?.config[key] ?? opts[0]?.id)
    }
    return out
  }, [algorithm.data, optionChoice])
  const preset = algorithm.data?.presets.find((p) => Object.entries(p.options).every(([k, v]) => options[k] === v))
  const [startError, setStartError] = useState<string | null>(null)

  const stored = problemId ? chosen[problemId] : undefined
  const [listKey, setListKey] = useState(0)
  const runs = useRunList(id, String(listKey))
  const sortedRuns = runs.filter((r) => r.problem === problemId).sort((a, b) => b.id.localeCompare(a.id))
  const runId =
    stored && (stored === created || sortedRuns.some((r) => r.id === stored)) ? stored : (sortedRuns[0]?.id ?? null)
  // Once a run finishes, it joins the list of recorded runs.
  const run = useRun(id, runId, () => setListKey((k) => k + 1))

  // ---- debugger ----
  const recognizer = algorithm.data?.recognizer ?? 'recognizer'
  const [bpList, setBpList] = usePersistentState<number[]>(`breakpoints.${recognizer}`, [])
  const breakpoints = useMemo(() => new Set(bpList), [bpList])
  const [speed, setSpeed] = usePersistentState('simulation.speed', 1)
  const dbg = useDebugger(runId, run.snapshots, run.status, breakpoints, speed)
  const snap = run.snapshots[dbg.cursor] ?? null

  const pseudocode =
    run.detail?.run.pseudocode ??
    algorithm.data?.pseudocode.find((p) => Object.entries(p.options).every(([k, v]) => options[k] === v))?.lines ??
    NO_LINES
  const runConfig = run.detail?.run.config ?? options
  const runTag = run.detail ? (run.detail.run.tag ?? String(run.detail.run.config.scoring)) : (preset?.id ?? 'custom')
  // Runs recorded before lines carried goal_loop take it from the current listing.
  const loopSource = pseudocode.some((l) => l.goal_loop !== undefined)
    ? pseudocode
    : (algorithm.data?.pseudocode[0]?.lines ?? NO_LINES)
  const goalLoopLines = useMemo(() => new Set(loopSource.filter((l) => l.goal_loop).map((l) => l.line)), [loopSource])

  const startRun = async (mode: Mode) => {
    if (!problemId || !isLive) return
    setStartError(null)
    try {
      const res = await post<RunDetail>(`live/experiments/${id}/runs`, { problem: problemId, config: options })
      setCreated(res.run.id)
      setChosen((c) => ({ ...c, [problemId]: res.run.id }))
      setListKey((k) => k + 1)
      dbg.begin(res.run.id, mode)
    } catch (e) {
      setStartError(e instanceof ApiError ? e.message : String(e))
    }
  }
  const stopRun = async () => {
    if (runId) await post(`live/experiments/${id}/runs/${runId}/stop`, {}).catch(() => undefined)
  }

  const canStart = isLive && Boolean(problemId)
  const hasRun = runId !== null && run.snapshots.length > 0
  const finished = run.status !== 'running' && hasRun && dbg.cursor === dbg.last
  const actions = {
    step: () => (hasRun ? dbg.step() : canStart && startRun('paused')),
    back: () => hasRun && dbg.back(),
    cont: () => (hasRun ? dbg.cont() : canStart && startRun('continue')),
    toggle: (line: number) => {
      dbg.commit()
      setBpList((l) => (l.includes(line) ? l.filter((x) => x !== line) : [...l, line].sort((a, b) => a - b)))
    },
  }

  // Debugger keys: F5 continue, F10 step, Shift+F10 step back, F9 breakpoint on the current line.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (el.closest('input, select, textarea')) return
      if (e.key === 'F5') actions.cont()
      else if (e.key === 'F10') (e.shiftKey ? actions.back : actions.step)()
      else if (e.key === 'F9' && snap?.line) actions.toggle(snap.line)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const focus = useFocus(snap, runId, goalLoopLines)

  return (
    <>
      <PageHeader eyebrow={`Simulation · ${id}`} title={exp.data ? exp.data.title : 'Simulation'} />
      {exp.loading && <Loading />}
      {exp.error && <LoadError error={exp.error} />}

      {problems.data && (
        <div className="problem-bar">
          <label>
            Problem
            <select value={problemId ?? ''} onChange={(e) => setProblem(e.target.value)}>
              {groupProblems(problems.data).map(([group, items]) => (
                <optgroup key={group} label={group}>
                  {items.map((p) => (
                    <option key={p.id} value={p.id}>
                      {problemLabel(p)}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          {detail.data && <ProblemFacts detail={detail.data} />}
        </div>
      )}
      {problems.error && <p className="muted small">Observed paths: {problems.error.message}</p>}

      {algorithm.data && problemId && (
        <div className="run-bar">
          <label>
            Run
            <select
              value={runId ?? ''}
              onChange={(e) => problemId && setChosen((c) => ({ ...c, [problemId]: e.target.value }))}
              disabled={sortedRuns.length === 0 && !created}
            >
              {runId === created && created && !sortedRuns.some((r) => r.id === created) && (
                <option value={created}>New run · {run.status === 'running' ? 'computing…' : run.status}</option>
              )}
              {sortedRuns.length === 0 && !created && <option value="">No runs yet</option>}
              {sortedRuns.map((r) => (
                <option key={r.id} value={r.id}>
                  {runLabel(r)}
                </option>
              ))}
            </select>
          </label>
          {isLive && run.status === 'running' && (
            <button type="button" className="button button-quiet" onClick={stopRun}>
              <StopIcon /> Stop
            </button>
          )}
          {!isLive && <span className="muted small run-bar-note">Recorded runs from the live app.</span>}
        </div>
      )}
      {algorithm.data && problemId && isLive && (
        <fieldset className="new-run">
          <legend>New run</legend>
          {algorithm.data.presets.length > 0 && (
            <label>
              Variant
              <select
                value={preset?.id ?? ''}
                onChange={(e) => {
                  const p = algorithm.data?.presets.find((x) => x.id === e.target.value)
                  if (p) setOptionChoice(p.options)
                }}
              >
                {!preset && <option value="">Custom</option>}
                {algorithm.data.presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {Object.entries(algorithm.data.options).map(([key, opts]) => (
            <label key={key}>
              {optionName(key)}
              <select value={options[key]} onChange={(e) => setOptionChoice({ ...options, [key]: e.target.value })}>
                {opts.map((o) => (
                  <option key={o.id} value={o.id} title={o.label}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <button type="button" className="button" onClick={() => startRun('continue')} disabled={!canStart}>
            <PlayIcon /> Start
          </button>
          <span className="muted small run-bar-note">
            Uses the experiment&apos;s settings with these options, and stops at your breakpoints.
          </span>
        </fieldset>
      )}
      {startError && <p className="form-error">Could not start a run: {startError}</p>}
      {run.error && <LoadError error={run.error} />}
      {run.detail?.error && <p className="form-error">The run failed: {run.detail.error.error}</p>}

      <div className="sim-toolbar" role="toolbar" aria-label="Debugger controls">
        <button type="button" className="button button-quiet" onClick={dbg.reset} disabled={!hasRun} title="Back to the start">
          <ResetIcon /> Reset
        </button>
        <button
          type="button"
          className="button button-quiet"
          onClick={actions.back}
          disabled={!hasRun || dbg.cursor === 0}
          title="Step back (Shift+F10)"
        >
          <StepBackIcon /> Back
        </button>
        <button
          type="button"
          className="button button-quiet"
          onClick={actions.step}
          disabled={hasRun ? dbg.cursor >= dbg.last : !canStart}
          title="Step to the next line (F10)"
        >
          <StepIcon /> Step
        </button>
        <button
          type="button"
          className="button button-quiet"
          onClick={actions.cont}
          disabled={hasRun ? finished : !canStart}
          title="Continue to the next breakpoint (F5)"
        >
          <ContinueIcon /> Continue
        </button>
        {dbg.mode === 'play' ? (
          <button type="button" className="button" onClick={dbg.pause}>
            <PauseIcon /> Pause
          </button>
        ) : (
          <button type="button" className="button" onClick={dbg.play} disabled={!hasRun || finished} title="Step automatically; pauses at breakpoints">
            <PlayIcon /> Play
          </button>
        )}
        <label className="sim-speed">
          Speed
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {SPEEDS.map((v) => (
              <option key={v} value={v}>
                {v}×
              </option>
            ))}
          </select>
        </label>
        <span className="sim-status muted small" aria-live="polite">
          {statusText(run.status, hasRun, dbg.cursor, dbg.last, dbg.mode)}
        </span>
      </div>
      {hasRun && (
        <input
          className="sim-scrubber"
          type="range"
          min={0}
          max={Math.max(0, dbg.last)}
          value={dbg.cursor}
          onChange={(e) => dbg.seek(Number(e.target.value))}
          aria-label="Position in the run"
        />
      )}

      <div className="debugger">
        <div className="dbg-side">
          {algorithm.data && (
            <CodePanel
              title={`${algorithm.data.title} · ${runTag}`}
              lines={pseudocode}
              current={snap?.phase === 'line' ? snap.line : null}
              finished={snap?.phase === 'done'}
              breakpoints={breakpoints}
              onToggle={actions.toggle}
            />
          )}
          {algorithm.error && <LoadError error={algorithm.error} />}
          {algorithm.data && (
            <VariablesPanel
              snap={snap}
              view={algorithm.data.view}
              config={runConfig}
              observations={detail.data?.observations.length ?? 0}
            />
          )}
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
              <SceneView geometry={geometry.data} goalset={sceneGoalset} track={track} focus={focus} />
            </Suspense>
          )}
        </div>
      </div>

      {run.detail?.summary && (
        <RunResultStrip
          result={run.detail.summary}
          rankings={run.detail.summary.rankings ?? rankingsFromSnapshots(run.snapshots)}
          t={snap?.vars.t}
        />
      )}

      {goalset.data && <GoalTable goalset={goalset.data} start={problemStart} goal={detail.data?.problem.goal ?? null} />}
      {goalset.error && <LoadError error={goalset.error} />}
    </>
  )
}

function runLabel(r: RunResult): string {
  const when = new Date(r.created).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
  const m = r.measures
  return `${when} · ${r.tag ?? r.scoring} · convergence ${(m.convergence * 100).toFixed(0)}%`
}

function statusText(status: string | null, hasRun: boolean, cursor: number, last: number, mode: Mode): string {
  if (!hasRun) return status === 'running' ? 'Starting…' : 'No run selected'
  const where = `Event ${cursor + 1} of ${last + 1}`
  if (status === 'running') return mode === 'continue' ? `Running… ${where}` : `${where} · still computing`
  if (status === 'interrupted') return `${where} · interrupted (the server restarted)`
  if (status === 'error') return `${where} · failed`
  return where
}

function Empty({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="empty-inline">
      <p>{title}</p>
      {detail && <p className="muted small">{detail}</p>}
    </div>
  )
}

function GoalTable({ goalset, start, goal }: { goalset: StoredGoalSet; start: string | null; goal: string | null }) {
  const rows = goalset.points
    ? goalset.points.map((p) => ({
        ...p,
        note: [p.label === start ? 'Start of this problem' : p.label === goal ? 'True goal of this problem' : '', p.note]
          .filter(Boolean)
          .join(' · '),
      }))
    : [...(goalset.start ? [{ ...goalset.start, note: 'Start' }] : []), ...(goalset.goals ?? [])]
  return (
    <section aria-labelledby="goalset-title" className="goalset">
      <h2 id="goalset-title">{goalset.points ? 'Points' : 'Start and goals'}</h2>
      <p className="muted small">
        {goalset.title} <code>{goalset.id}</code>
        {goalset.points && ' · each problem starts at one point; the others are its candidate goals.'}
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
              <tr key={r.label} data-current={r.label === start || r.label === goal}>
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

/** The start and goals the 3D view draws: a point set's are the problem's start and every other point. */
function goalsetFor(gs: StoredGoalSet | null, start: string | null): GoalSet | null {
  if (!gs) return null
  if (!gs.points) return gs.start && gs.goals ? { ...gs, start: gs.start, goals: gs.goals } : null
  const s = gs.points.find((p) => p.label === start)
  if (!s) return null
  return { ...gs, start: { label: s.label, pose: s.pose }, goals: gs.points.filter((p) => p !== s) }
}

const OPTION_NAMES: Record<string, string> = { scoring: 'Scoring', recompute: 'Recompute', prune: 'Prune' }

function optionName(key: string): string {
  return OPTION_NAMES[key] ?? key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, ' ')
}

/** Problems grouped by start point (point sets) or by goal. */
function groupProblems(list: ProblemList): [string, ProblemList['problems']][] {
  const groups = new Map<string, ProblemList['problems']>()
  for (const p of list.problems) {
    const key = p.start !== undefined ? `From ${p.start}` : `Goal ${p.goal}`
    groups.set(key, [...(groups.get(key) ?? []), p])
  }
  return [...groups.entries()]
}

function problemLabel(p: ProblemList['problems'][number]): string {
  if (p.start === undefined) return p.id
  const path = p.id.split('_').at(-1)
  return `${p.start} → ${p.goal} · path ${path}${p.solved ? '' : ' (unsolved)'}`
}

function ProblemFacts({ detail }: { detail: ProblemDetail }) {
  const { problem, observations, observation_sampling } = detail
  return (
    <dl className="problem-facts">
      {problem.start !== undefined && (
        <div>
          <dt>Start</dt>
          <dd>{problem.start}</dd>
        </div>
      )}
      <div>
        <dt>True goal</dt>
        <dd>{problem.goal}</dd>
      </div>
      <div>
        <dt>Path</dt>
        <dd>
          {problem.kind === 'detour'
            ? `Detour via ${problem.via?.decoy ?? '?'}`
            : problem.kind === 'optimal'
              ? 'RRT* (optimal)'
              : `RRT*${problem.generator?.time_limit ? `, ${Math.round(problem.generator.time_limit)} s` : ''}`}
          {problem.kind === 'detour' && problem.length_ratio_to_optimal
            ? `, ${problem.length_ratio_to_optimal.toFixed(2)}× optimal`
            : ''}
        </dd>
      </div>
      <div>
        <dt>Length</dt>
        <dd>{problem.length.toFixed(1)}</dd>
      </div>
      <div>
        <dt>Observations</dt>
        <dd>
          {observations.length} <span className="muted">({observation_sampling})</span>
        </dd>
      </div>
      {!problem.solved && (
        <div>
          <dt>Note</dt>
          <dd className="warn">The planner did not reach the goal exactly</dd>
        </div>
      )}
    </dl>
  )
}
