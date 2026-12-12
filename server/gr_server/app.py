"""HTTP API for GR Playground.

Static-export contract: every route that the static site needs is a GET that
returns JSON and takes no query parameters, so `/api/<path>` can be written to
`data/<path>.json` by `export_static.py`. Interactive routes that change state
(running the planner, editing a scene) are live-only and go under `/api/live/`.
"""

import json
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .paths import DATASETS_DIR, EXPERIMENTS_DIR, REPO_ROOT, SCENES_DIR  # noqa: F401  (REPO_ROOT used by export_static)

app = FastAPI(title="GR Playground API")


def _read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def experiment_ids() -> list[str]:
    return sorted(
        p.name for p in EXPERIMENTS_DIR.iterdir() if (p / "experiment.json").is_file()
    )


def _experiment_dir(experiment_id: str) -> Path:
    if experiment_id not in experiment_ids():
        raise HTTPException(status_code=404, detail=f"Unknown experiment: {experiment_id}")
    return EXPERIMENTS_DIR / experiment_id


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "mode": "live"}


@app.get("/api/experiments")
def list_experiments() -> list[dict]:
    items = []
    for eid in experiment_ids():
        exp = _read_json(EXPERIMENTS_DIR / eid / "experiment.json")
        pub_path = EXPERIMENTS_DIR / eid / "published.json"
        published = None
        if pub_path.is_file():
            tables = _read_json(pub_path).get("tables") or []
            published = "numbers" if any(t.get("kind", "measures") == "measures" for t in tables) else "figures"
        items.append(
            {
                "id": exp["id"],
                "title": exp["title"],
                "kind": exp.get("kind", "custom"),
                "year": exp.get("paper", {}).get("year"),
                "summary": exp.get("summary", ""),
                # What the paper reports: "numbers" (a table comparable with our results), "figures", or None.
                "published": published,
                # The paper experiment whose problems this one runs (the default comparison).
                "baseline": exp.get("baseline"),
            }
        )
    return items


@app.get("/api/experiments/{experiment_id}")
def get_experiment(experiment_id: str) -> dict:
    return _read_json(_experiment_dir(experiment_id) / "experiment.json")


@app.get("/api/experiments/{experiment_id}/published")
def get_published(experiment_id: str) -> dict:
    path = _experiment_dir(experiment_id) / "published.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No published results for this experiment")
    return _read_json(path)


@app.get("/api/experiments/{experiment_id}/runs")
def list_runs(experiment_id: str) -> list[dict]:
    runs_dir = _experiment_dir(experiment_id) / "runs"
    if not runs_dir.is_dir():
        return []
    return [
        _read_json(p / "summary.json")
        for p in sorted(runs_dir.iterdir())
        if (p / "summary.json").is_file()
    ]


@app.get("/api/experiments/{experiment_id}/results")
def get_results(experiment_id: str) -> dict:
    """All finished runs of the experiment, as mean and standard deviation per variant."""
    from .engine.recognizers import RECOGNIZERS
    from .engine.results import experiment_results

    exp_dir = _experiment_dir(experiment_id)
    cfg = _read_json(exp_dir / "experiment.json").get("config", {})
    rec = RECOGNIZERS[cfg.get("recognizer", "online_goal_mirroring")]
    ds_index = DATASETS_DIR / str(cfg.get("observations")) / "dataset.json"
    total = len(_read_json(ds_index)["problems"]) if cfg.get("observations") and ds_index.is_file() else None
    return experiment_results(exp_dir, rec, total)


@app.get("/api/experiments/{experiment_id}/algorithm")
def get_algorithm(experiment_id: str) -> dict:
    """The recognizer the experiment runs: settings, options a run can choose, variables view, pseudocode."""
    from .engine.recognizers import RECOGNIZERS
    from .engine.recognizers.base import option_combinations
    from .engine.runner import DEFAULTS, resolve_config

    _experiment_dir(experiment_id)
    try:
        cfg = resolve_config(experiment_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    rec = RECOGNIZERS[cfg["recognizer"]]
    return {
        "recognizer": cfg["recognizer"],
        "title": rec.TITLE,
        "config": cfg,
        "defaults": DEFAULTS,
        "options": rec.OPTIONS,
        "presets": rec.PRESETS,
        "view": rec.VIEW,
        # One listing per combination of options (they change some lines' text).
        "pseudocode": [
            {"options": combo, "lines": rec.pseudocode({**cfg, **combo})}
            for combo in option_combinations(rec.OPTIONS)
        ],
    }


RUN_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[A-Za-z0-9_]+-[a-z_]+-[0-9a-f]{4}$")


def _run_dir(experiment_id: str, run_id: str) -> Path:
    if not RUN_ID.match(run_id):
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    rdir = _experiment_dir(experiment_id) / "runs" / run_id
    if not (rdir / "run.json").is_file():
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    return rdir


@app.get("/api/experiments/{experiment_id}/runs/{run_id}")
def get_run(experiment_id: str, run_id: str) -> dict:
    """What was run (configuration, pseudocode), its status, and its summary when done."""
    from .engine.runner import run_status

    rdir = _run_dir(experiment_id, run_id)
    status = run_status(rdir)
    return {
        "run": _read_json(rdir / "run.json"),
        "status": status,
        "summary": _read_json(rdir / "summary.json") if status == "done" else None,
        "error": _read_json(rdir / "error.json") if status == "error" else None,
    }


@app.get("/api/experiments/{experiment_id}/runs/{run_id}/trace")
def get_trace(experiment_id: str, run_id: str) -> list[dict]:
    """Every event recorded so far, one per pseudocode line executed."""
    from .engine.runner import read_trace

    return read_trace(_run_dir(experiment_id, run_id))


class RunRequest(BaseModel):
    problem: str
    config: dict = {}


MAX_CONCURRENT_RUNS = max(1, (os.cpu_count() or 2) - 2)


@app.post("/api/live/experiments/{experiment_id}/runs")
def create_run(experiment_id: str, req: RunRequest) -> dict:
    """Start a run in a background process; follow it with the live trace route."""
    from .engine import runner

    _experiment_dir(experiment_id)
    if runner.active_runs() >= MAX_CONCURRENT_RUNS:
        raise HTTPException(status_code=429, detail="Too many runs in progress; wait for one to finish")
    try:
        run = runner.start_run(experiment_id, req.problem, req.config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"run": run, "status": "running", "summary": None, "error": None}


@app.get("/api/live/experiments/{experiment_id}/runs/{run_id}/trace")
def follow_trace(experiment_id: str, run_id: str, start: int = 0) -> dict:
    """Events from `start` on, and the run's status: poll until status is not 'running'."""
    from .engine.runner import read_trace, run_status

    rdir = _run_dir(experiment_id, run_id)
    status = run_status(rdir)  # read before the trace, so a 'done' status means the trace is complete
    events = read_trace(rdir, start)
    return {"status": status, "start": start, "events": events, "next": start + len(events)}


@app.post("/api/live/experiments/{experiment_id}/runs/{run_id}/stop")
def stop_run(experiment_id: str, run_id: str) -> dict:
    from .engine.runner import stop_run as stop

    _run_dir(experiment_id, run_id)
    return {"stopped": stop(experiment_id, run_id)}


def _experiment_config(experiment_id: str) -> dict:
    return _read_json(_experiment_dir(experiment_id) / "experiment.json").get("config", {})


def _dataset(experiment_id: str) -> tuple[dict, Path]:
    cfg = _experiment_config(experiment_id)
    ds_id = cfg.get("observations")
    if not ds_id:
        raise HTTPException(status_code=404, detail="This experiment has no observed paths configured")
    ds_dir = DATASETS_DIR / ds_id
    if not (ds_dir / "dataset.json").is_file():
        raise HTTPException(status_code=404, detail=f"Dataset {ds_id} has not been generated")
    return _read_json(ds_dir / "dataset.json"), ds_dir


@app.get("/api/experiments/{experiment_id}/problems")
def list_problems(experiment_id: str) -> dict:
    """The experiment's recognition problems: one observed path each."""
    ds, _ = _dataset(experiment_id)
    cfg = _experiment_config(experiment_id)
    return {
        "dataset": {k: ds[k] for k in ("id", "title", "scene", "goalset", "created", "generator")},
        "observation_sampling": cfg.get("observation_sampling", "even:10"),
        "problems": ds["problems"],
    }


@app.get("/api/experiments/{experiment_id}/problems/{problem_id}")
def get_problem(experiment_id: str, problem_id: str) -> dict:
    """One problem's observed path and the observations the recognizer will see."""
    from .engine.observations import sample

    ds, ds_dir = _dataset(experiment_id)
    path = ds_dir / "problems" / f"{problem_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Unknown problem: {problem_id}")
    problem = _read_json(path)
    cfg = _experiment_config(experiment_id)
    method = cfg.get("observation_sampling", "even:10")
    bounds = _read_json(SCENES_DIR / ds["scene"] / "scene.json")["bounds"]
    diagonal = float(sum((hi - lo) ** 2 for lo, hi in zip(bounds["min"], bounds["max"])) ** 0.5)
    return {
        "problem": problem,
        "observation_sampling": method,
        "observations": sample(problem["path"], method, bounds_diagonal=diagonal),
    }


def _scene_dir(scene_id: str) -> Path:
    path = SCENES_DIR / scene_id
    if not (path / "scene.json").is_file():
        raise HTTPException(status_code=404, detail=f"Unknown scene: {scene_id}")
    return path


@app.get("/api/scenes/{scene_id}/goalsets/{goalset_id}")
def get_goalset(scene_id: str, goalset_id: str) -> dict:
    path = _scene_dir(scene_id) / "goalsets" / f"{goalset_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Unknown goal set: {goalset_id}")
    return _read_json(path)


@app.get("/api/live/scenes/{scene_id}/geometry")
def get_scene_geometry(scene_id: str) -> dict:
    """Triangles of the environment and robot in the planner's frame, for 3D display.

    Live only: the meshes come from OMPL.app, whose license forbids redistribution,
    so they are never written into a static build.
    """
    from .engine.scene import load_scene  # heavy imports only when needed

    _scene_dir(scene_id)
    scene = load_scene(scene_id)
    return {
        "scene": scene_id,
        "frame": "planner (z up)",
        "bounds": {"min": scene.bounds_min.tolist(), "max": scene.bounds_max.tolist()},
        "levels": scene.definition.get("levels"),
        # flat [x0, y0, z0, x1, ...], three vertices per triangle
        "environment": scene.env_triangles.reshape(-1).round(3).tolist(),
        # robot frame: the pose's (x, y, z) is the origin
        "robot": scene.robot_triangles.reshape(-1).round(3).tolist(),
    }


def static_routes() -> list[str]:
    """Every GET route the static site needs, with parameters filled in."""
    routes = ["/api/experiments"]
    for eid in experiment_ids():
        routes.append(f"/api/experiments/{eid}")
        if (EXPERIMENTS_DIR / eid / "published.json").is_file():
            routes.append(f"/api/experiments/{eid}/published")
        routes.append(f"/api/experiments/{eid}/runs")
        routes.append(f"/api/experiments/{eid}/results")
        runs = EXPERIMENTS_DIR / eid / "runs"
        for rdir in sorted(runs.iterdir()) if runs.is_dir() else []:
            if (rdir / "summary.json").is_file():  # finished runs only
                routes += [f"/api/experiments/{eid}/runs/{rdir.name}", f"/api/experiments/{eid}/runs/{rdir.name}/trace"]
        cfg = _read_json(EXPERIMENTS_DIR / eid / "experiment.json").get("config", {})
        ds_index = DATASETS_DIR / str(cfg.get("observations")) / "dataset.json"
        if cfg.get("observations") and ds_index.is_file():
            routes.append(f"/api/experiments/{eid}/algorithm")
            routes.append(f"/api/experiments/{eid}/problems")
            for prob in _read_json(ds_index)["problems"]:
                routes.append(f"/api/experiments/{eid}/problems/{prob['id']}")
        if cfg.get("scene") and cfg.get("goalset"):
            route = f"/api/scenes/{cfg['scene']}/goalsets/{cfg['goalset']}"
            if route not in routes:
                routes.append(route)
    # /api/live/* is never exported (see get_scene_geometry).
    return routes
