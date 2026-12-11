# GR_Playground

An app for running online goal-recognition experiments in continuous 3D navigation. Every
experiment is a configuration: scene, goals, start, observations, recognition algorithm and its
scoring, planner and cost function. None of these is fixed; the first experiments use the OMPL
*cubicles* environment and goal mirroring because that is what the papers below use. Experiments run step by step or in full play mode,
and their results can be compared.

The first experiments are those of Vered, Kaminka & Biham (ACS 2016) and Vered & Kaminka
(IJCAI 2017). Running them shows what the app needs to support, and their results are the
baseline for comparisons.

## Layout

| Path | What it is |
| --- | --- |
| `scenes/<id>/` | Scene definitions (`scene.json`) and goal sets (`goalsets/*.json`: start and goals). |
| `datasets/<id>/` | Generated observed paths (`dataset.json` + `problems/*.json`). Committed, because time-limited planner runs cannot be replayed from a seed. |
| `experiments/<id>/` | One folder per experiment: `experiment.json` (setup), `published.json` (paper results), later `runs/`. |
| `server/` | Python API (FastAPI). Serves the experiments; later runs the recognizer and planner. |
| `web/` | The web app (Vite + React + TypeScript). |
| `docs/` | The two papers. |

## Run it (live mode)

Needs [uv](https://docs.astral.sh/uv/) and Node 20+. The server uses Python 3.11 (uv installs
it): OMPL 1.7.0, the last PyPI release that includes the TRRT planner, crashes under 3.12.

```sh
# once: download the scene meshes (OMPL.app's license forbids redistributing them,
# so they are fetched from GitHub, pinned and checksum-verified, into server/assets/)
cd server && uv run python -m gr_server.engine.assets

# terminal 1: API on http://127.0.0.1:8000
cd server && uv run uvicorn gr_server.app:app --reload

# terminal 2: web app on http://localhost:5173 (proxies /api to the server)
cd web && npm install && npm run dev
```

## Static build (for hosting without a server)

```sh
cd web && npm run build:static
```

This snapshots every API route the app reads into `web/public/data/` and builds `web/dist/`.
Copy `dist/` into any folder of a website: it uses relative paths and hash URLs, so it needs
no server configuration. Interactive features that need the planner are live-only.

To keep that possible, every server route the static site needs is a parameter-free GET whose
path maps to a file: `/api/experiments/2017_mor` ↔ `data/experiments/2017_mor.json`
(see `server/gr_server/app.py`).

## Tests

```sh
cd server && PYTHONPATH= uv run pytest
```

`PYTHONPATH=` keeps ROS's (or any other) Python packages from loading as pytest plugins.

## Tools

```sh
# Generate observed paths for a goal set: an RRT* path to each goal and a detour via a
# point near another goal (5-minute RRT* runs, in parallel; about 5 minutes in total)
cd server && uv run python -m gr_server.tools.generate_paths ../scenes/cubicles/goalsets/2016_mor_estimated.json ../datasets/2016_mor_rrtstar --time 300
```

```sh
# Draw a goal set from above, like Figure 1a of the 2016 paper, with planned paths
cd server && uv run python -m gr_server.tools.render_scene ../scenes/cubicles/goalsets/2016_mor_estimated.json out.png --paths
```
