"""HTTP API for GR Playground.

Static-export contract: every route that the static site needs is a GET that
returns JSON and takes no query parameters, so `/api/<path>` can be written to
`data/<path>.json` by `export_static.py`. Interactive routes that change state
(running the planner, editing a scene) are live-only and go under `/api/live/`.
"""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException

from .paths import EXPERIMENTS_DIR, REPO_ROOT, SCENES_DIR  # noqa: F401  (REPO_ROOT used by export_static)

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
        items.append(
            {
                "id": exp["id"],
                "title": exp["title"],
                "kind": exp.get("kind", "custom"),
                "year": exp.get("paper", {}).get("year"),
                "summary": exp.get("summary", ""),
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
        cfg = _read_json(EXPERIMENTS_DIR / eid / "experiment.json").get("config", {})
        if cfg.get("scene") and cfg.get("goalset"):
            route = f"/api/scenes/{cfg['scene']}/goalsets/{cfg['goalset']}"
            if route not in routes:
                routes.append(route)
    # /api/live/* is never exported (see get_scene_geometry).
    return routes
