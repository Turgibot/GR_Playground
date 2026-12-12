import { hrefFor } from '../hooks/useRoute'

export function Home() {
  return (
    <article className="page">
      <header className="page-header hero">
        <p className="eyebrow">Goal recognition · 3D navigation</p>
        <h1>GR Playground</h1>
        <div className="lede">
          <p>
            A robot moves through a 3D environment towards one of several goals. As each new
            position is observed, a recognizer has to say which goal the robot is heading for, as
            early and as reliably as possible.
          </p>
          <p>
            This app runs goal-recognition experiments. Every experiment is a configuration. The
            first ones are the <em>cubicles</em> experiments from Mor Vered and
            Gal Kaminka's goal-recognition papers: running them shows what the app needs to support,
            and their results serve as the baseline for comparisons.
          </p>
        </div>
      </header>

      <section>
        <h2>What it is for</h2>
        <div className="card-grid three">
          <div className="card">
            <h3>Run</h3>
            <p>
              Run an experiment step by step or in full play mode, and watch how the recognizer
              ranks the goals after each observation.
            </p>
          </div>
          <div className="card">
            <h3>Configure</h3>
            <p>
              Set up an experiment: scene, goals, start, observations, recognizer and its scoring,
              planner and cost function.
            </p>
          </div>
          <div className="card">
            <h3>Compare</h3>
            <p>
              Put any experiment next to a baseline and see where it does better or worse, in
              charts and in plain numbers.
            </p>
          </div>
        </div>
      </section>

      <section>
        <h2>What an experiment is made of</h2>
        <p>
          Every part below is set in the experiment's configuration, so two experiments can differ
          in any one of them and be compared.
        </p>
        <dl className="facts">
          <dt>Scene</dt>
          <dd>The 3D environment and the robot that moves through it.</dd>
          <dt>Goals and start</dt>
          <dd>Where the robot starts and the candidate goals it might be heading for.</dd>
          <dt>Observations</dt>
          <dd>The paths the robot actually takes, and how they are revealed to the recognizer, one observation at a time.</dd>
          <dt>Recognizer</dt>
          <dd>The goal-recognition algorithm, how it scores and ranks the goals, and any heuristics it uses.</dd>
          <dt>Planner</dt>
          <dd>The motion planner the recognizer calls, if it uses one, and its time limit.</dd>
          <dt>Cost function</dt>
          <dd>How the cost of a path is measured, for example its length.</dd>
          <dt>Measures</dt>
          <dd>How a run is scored, such as how early and how often the correct goal is ranked first, and how much planning it took.</dd>
        </dl>
      </section>

      <section>
        <h2>How to use it</h2>
        <ol className="steps">
          <li>
            <div>
              <h3>Load an experiment</h3>
              <p>
                Pick one in the sidebar or on the Experiments page. <code>2016_mor</code> is the
                2016 paper's experiment and <code>2017_mor</code> the 2017 paper's. Experiments
                you configure will appear in the same list.
              </p>
            </div>
            <a className="button" href={hrefFor('experiments')}>Experiments</a>
          </li>
          <li>
            <div>
              <h3>Look at its results</h3>
              <p>
                Results averages every run of the loaded experiment per variant (mean and standard
                deviation), and lists each run.
              </p>
            </div>
            <a className="button" href={hrefFor('results')}>Results</a>
          </li>
          <li>
            <div>
              <h3>Compare</h3>
              <p>
                Set our runs against what the paper reported (the default baseline) or against
                other experiments, as tables, differences or charts.
              </p>
            </div>
            <a className="button" href={hrefFor('compare')}>Compare</a>
          </li>
        </ol>
        <p className="muted small">
          The sidebar folds away with the arrow at its top, and the app remembers whether you
          left it open and which experiment you loaded.
        </p>
      </section>

      <section>
        <h2>What works today</h2>
        <ul className="status-list">
          <li data-done="true">The two paper experiments, described from the papers</li>
          <li data-done="true">The results the papers published</li>
          <li data-done="true">The cubicles scene in 3D, with the observed paths of the 2016 and 2017 experiments</li>
          <li data-done="true">
            Running a recognizer on one problem and debugging its pseudocode: breakpoints, step, step back, continue,
            play
          </li>
          <li data-done="true">
            The 2017 recognizer with its RECOMPUTE and PRUNE heuristics, and the paper&apos;s five variants
          </li>
          <li data-done="true">
            A new recognizer without a planner: geodesic distance fields over the free space, with cost-difference
            or heading evidence, run on the paper experiments&apos; problems
          </li>
          <li data-done="true">
            Batch runs of every problem and variant, with several seeds and repeats, and how much the results move
            from pass to pass
          </li>
          <li data-done="false">
            Configuring experiments: scene, goals, start, recognizer, planner, cost function (partly: a run chooses
            the recognizer&apos;s options)
          </li>
          <li data-done="true">
            Results per variant over all runs, and comparing them with the paper or another experiment
          </li>
        </ul>
      </section>
    </article>
  )
}
