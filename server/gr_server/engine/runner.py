"""Run a recognizer on one problem of an experiment, in its own process.

A run lives in experiments/<experiment>/runs/<run id>/:
  run.json      what was run: experiment, problem, resolved configuration, pseudocode
  trace.jsonl   one event per line, written as the run progresses
  summary.json  written at the end: ranks of the true goal, measures, planner statistics
  error.json    written instead of summary.json if the run failed

Runs execute in a spawned process: OMPL's seed is per process, and its
interpreter-shutdown crash is avoided by leaving with clean_exit().
"""

from __future__ import annotations

import json
import multiprocessing as mp
import secrets
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from ..paths import DATASETS_DIR, EXPERIMENTS_DIR, SCENES_DIR

# Settings the papers leave open; every one can be overridden per experiment or run.
DEFAULTS = {
    "recognizer": "online_goal_mirroring",
    "scoring": "ratio",
    "planner": "TRRT",
    "planner_time_limit": 1.0,
    "planner_simplify": True,
    "planner_check_resolution": 0.01,
    "cost": "path_length",
    "tie_break": "goal_order",
    "difference_epsilon": 1.0,
    "observation_sampling": "even:10",
}

COSTS = {
    "path_length": "Length of the path's position polyline",
}

_processes: dict[str, mp.Process] = {}


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def runs_dir(experiment_id: str) -> Path:
    return EXPERIMENTS_DIR / experiment_id / "runs"


def resolve_config(experiment_id: str, overrides: dict | None = None) -> dict:
    exp = _read(EXPERIMENTS_DIR / experiment_id / "experiment.json")
    cfg = {**DEFAULTS, **exp.get("config", {}), **(overrides or {})}
    for key in ("scene", "goalset", "observations"):
        if not cfg.get(key):
            raise ValueError(f"Experiment {experiment_id} has no {key!r} configured")
    if cfg["cost"] not in COSTS:
        raise ValueError(f"Unknown cost function {cfg['cost']!r}")
    return cfg


def start_run(experiment_id: str, problem_id: str, overrides: dict | None = None) -> dict:
    from .recognizers import RECOGNIZERS

    cfg = resolve_config(experiment_id, overrides)
    if cfg["recognizer"] not in RECOGNIZERS:
        raise ValueError(f"Unknown recognizer {cfg['recognizer']!r}")
    if not (DATASETS_DIR / cfg["observations"] / "problems" / f"{problem_id}.json").is_file():
        raise ValueError(f"Unknown problem {problem_id!r} in dataset {cfg['observations']}")
    cfg.setdefault("seed", secrets.randbelow(2**31))

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{problem_id}-{cfg['scoring']}-{secrets.token_hex(2)}"
    rdir = runs_dir(experiment_id) / run_id
    rdir.mkdir(parents=True)
    run = {
        "id": run_id,
        "experiment": experiment_id,
        "problem": problem_id,
        "config": cfg,
        "pseudocode": RECOGNIZERS[cfg["recognizer"]].pseudocode(cfg["scoring"]),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _write(rdir / "run.json", run)

    proc = mp.get_context("spawn").Process(target=_child, args=(str(rdir),), name=f"run-{run_id}")
    proc.start()
    _processes[run_id] = proc
    return run


def active_runs() -> int:
    for run_id, proc in list(_processes.items()):
        if not proc.is_alive():
            proc.join()
            del _processes[run_id]
    return len(_processes)


def run_status(rdir: Path) -> str:
    proc = _processes.get(rdir.name)
    alive = proc is not None and proc.is_alive()
    if (rdir / "summary.json").is_file():
        return "done"
    if (rdir / "error.json").is_file():
        return "error"
    if alive:
        return "running"
    return "interrupted"  # e.g. the server restarted while it ran


def read_trace(rdir: Path, start: int = 0) -> list[dict]:
    path = rdir / "trace.jsonl"
    if not path.is_file():
        return []
    events = []
    with path.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i < start:
                continue
            if not line.endswith("\n"):
                break  # the writer is mid-line
            events.append(json.loads(line))
    return events


def stop_run(experiment_id: str, run_id: str) -> bool:
    proc = _processes.get(run_id)
    if proc is None or not proc.is_alive():
        return False
    proc.terminate()
    proc.join(timeout=5)
    _write(runs_dir(experiment_id) / run_id / "error.json", {"error": "stopped by user"})
    return True


# ---- child process ----

def _child(run_dir: str) -> None:
    from . import clean_exit

    rdir = Path(run_dir)
    code = 0
    try:
        _execute(rdir)
    except Exception as exc:  # noqa: BLE001 - recorded for the user
        _write(rdir / "error.json", {"error": str(exc), "traceback": traceback.format_exc()})
        code = 1
    clean_exit(code)


def _execute(rdir: Path) -> None:
    import numpy as np

    from .measures import all_measures
    from .observations import sample
    from .planning import PlannerOptions, plan, position_length, seed_process
    from .recognizers import RECOGNIZERS
    from .recognizers.mirroring2016 import Context, PlanOutcome
    from .scene import load_scene

    run = _read(rdir / "run.json")
    cfg = run["config"]
    seed_process(int(cfg["seed"]))

    scene = load_scene(cfg["scene"])
    goalset = _read(SCENES_DIR / cfg["scene"] / "goalsets" / f"{cfg['goalset']}.json")
    problem = _read(DATASETS_DIR / cfg["observations"] / "problems" / f"{run['problem']}.json")
    diagonal = float(np.linalg.norm(scene.bounds_max - scene.bounds_min))
    observations = sample(problem["path"], cfg["observation_sampling"], bounds_diagonal=diagonal)

    opts = PlannerOptions(
        planner=cfg["planner"],
        time_limit=float(cfg["planner_time_limit"]),
        simplify=bool(cfg["planner_simplify"]),
        check_resolution=float(cfg["planner_check_resolution"]),
    )

    def plan_fn(a, b) -> PlanOutcome:
        r = plan(scene, tuple(a), tuple(b), opts)
        ok = r.solved and r.exact
        return PlanOutcome(poses=r.poses, cost=position_length(r.poses) if ok else float("inf"),
                           solved=ok, time=r.planning_time + r.simplify_time)

    goals = {g["label"]: tuple(g["pose"]) for g in goalset["goals"]}
    ctx = Context(
        goals=goals,
        start=tuple(goalset["start"]["pose"]),
        observations=[tuple(o["pose"]) for o in observations],
        true_goal=problem["goal"],
        scoring=cfg["scoring"],
        epsilon=float(cfg["difference_epsilon"]),
        plan=plan_fn,
        path_cost=lambda pts: position_length(np.c_[pts, np.zeros((len(pts), 4))]),
        tie_break=list(goals),
    )

    started = time.time()
    with (rdir / "trace.jsonl").open("w", encoding="utf-8") as trace:
        def sink(event: dict) -> None:
            trace.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
            trace.flush()

        result = RECOGNIZERS[cfg["recognizer"]].run(ctx, sink)

    _write(rdir / "summary.json", {
        "id": run["id"],
        "label": f"{run['problem']} · {cfg['scoring']}",
        "problem": run["problem"],
        "true_goal": problem["goal"],
        "scoring": cfg["scoring"],
        "seed": cfg["seed"],
        "observations": len(observations),
        "ranks_true": result["ranks_true"],
        "rankings": result["rankings"],
        "n_goals": len(goals),
        "measures": all_measures(result["ranks_true"], len(goals)),
        "planner_calls": result["planner_calls"],
        "planning_time": result["planning_time"],
        "wall_time": round(time.time() - started, 3),
        "events": result["events"],
        "created": run["created"],
        "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
