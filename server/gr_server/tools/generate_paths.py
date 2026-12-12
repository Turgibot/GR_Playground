"""Generate a dataset of observed paths: one optimal and one detour path per goal.

Optimal: RRT* from the start to the goal.
Detour:  RRT* from the start to a via point near a "decoy" goal, then RRT* from
         there to the goal. The decoy is the other goal whose route is the
         shortest one that is still at least `--min-detour` times longer than
         the direct route (estimated with quick TRRT plans). The via point lies
         `--via-offset` units from the decoy towards the goal.

Planner runs are time-limited, so they cannot be replayed from a seed: the
dataset stores the resulting paths, and is what experiments use.

Usage:
  uv run python -m gr_server.tools.generate_paths GOALSET OUT_DIR [--time 300] [--seed 2016] [--workers N]
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


# ---- worker side (imports OMPL; runs in forked processes) ----

def _plan_task(task: dict) -> dict:
    from ..engine.planning import PlannerOptions, plan, seed_process
    from ..engine.scene import load_scene

    seed_process(task["seed"])
    scene = load_scene(task["scene"])
    opts = PlannerOptions(planner=task["planner"], time_limit=task["time"], simplify=task["simplify"],
                          check_resolution=task["check_resolution"])
    r = plan(scene, tuple(task["start"]), tuple(task["goal"]), opts)
    return {
        "key": task["key"],
        "solved": r.solved,
        "exact": r.exact,
        "poses": r.poses.round(4).tolist(),
        "length": r.length,
        "position_length": r.position_length,
        "planning_time": r.planning_time,
        "seed": task["seed"],
        "planner": task["planner"],
        "time_limit": task["time"],
        "simplify": task["simplify"],
        "check_resolution": task["check_resolution"],
    }


def _run(tasks: list[dict], workers: int) -> dict[str, dict]:
    # fork: the parent never imports OMPL, and forked workers leave via os._exit,
    # so OMPL's crash in interpreter shutdown never happens. One task per process
    # because OMPL's seed can be set only once per process.
    ctx = mp.get_context("fork")
    with ctx.Pool(processes=min(workers, len(tasks)), maxtasksperchild=1) as pool:
        results = pool.map(_plan_task, tasks, chunksize=1)
    return {r["key"]: r for r in results}


# ---- parent side ----

def _valid_via(scene_id: str, decoy: np.ndarray, goal: np.ndarray, offset: float) -> list[float]:
    """A collision-free point `offset` units from the decoy, as close to the goal direction as possible.

    Tries the direction towards the goal first, then 64 other directions (sorted by
    how well they point at the goal), then shorter offsets.
    """
    from ..engine.scene import load_scene  # fcl only, no OMPL

    scene = load_scene(scene_id)
    to_goal = goal[:3] - decoy[:3]
    to_goal = to_goal / (np.linalg.norm(to_goal) or 1.0)
    # Fibonacci sphere of directions, best-aligned with the goal first
    k = np.arange(64) + 0.5
    phi = np.arccos(1 - 2 * k / 64)
    theta = np.pi * (1 + 5**0.5) * k
    dirs = np.c_[np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)]
    dirs = np.vstack([to_goal, dirs[np.argsort(-(dirs @ to_goal))]])
    for d in np.linspace(offset, offset / 4, 4):
        for u in dirs:
            pose = (*(decoy[:3] + u * d), *decoy[3:])
            if scene.is_valid(pose):
                return [round(float(v), 3) for v in pose]
    raise RuntimeError("No collision-free via point near the decoy")


def _dense_invalid(scene_id: str, poses: list, step: float = 2.0) -> int:
    """Collision-check a path every `step` units (position linear, rotation slerp, as OMPL interpolates),
    plus every observation each sampler would take from it: a graze shorter than `step` can fall on one."""
    from ..engine.observations import SAMPLING_OPTIONS, _arc_lengths, pose_at, sample
    from ..engine.scene import load_scene

    scene = load_scene(scene_id)
    path = np.asarray(poses, dtype=float)
    arc = _arc_lengths(path)
    diag = float(np.linalg.norm(scene.bounds_max - scene.bounds_min))
    checks = [pose_at(path, x, arc) for x in np.arange(0.0, arc[-1] + 1e-9, step)]
    checks += [o["pose"] for opt in SAMPLING_OPTIONS for o in sample(poses, opt["id"], bounds_diagonal=diag)]
    return sum(not scene.is_valid(tuple(c)) for c in checks)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("goalset", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--id", default=None, help="dataset id (default: out dir name)")
    ap.add_argument("--time", type=float, default=300.0, help="RRT* time limit per run, seconds")
    ap.add_argument("--estimate-time", type=float, default=1.0, help="TRRT limit for decoy selection, seconds")
    ap.add_argument("--min-detour", type=float, default=1.25)
    ap.add_argument("--via-offset", type=float, default=40.0)
    ap.add_argument("--seed", type=int, default=2016)
    ap.add_argument("--check-resolution", type=float, default=0.002,
                    help="collision-check spacing along motions, fraction of the space extent (OMPL default 0.01 misses thin walls)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()

    gs = json.loads(args.goalset.read_text(encoding="utf-8"))
    scene_id = gs["scene"]
    start = gs["start"]["pose"]
    goals = {g["label"]: g["pose"] for g in gs["goals"]}
    labels = list(goals)
    seed = iter(range(args.seed, args.seed + 10_000))

    def task(key, a, b, planner, t, simplify=True):
        return {"key": key, "scene": scene_id, "start": a, "goal": b, "planner": planner,
                "time": t, "simplify": simplify, "seed": next(seed), "check_resolution": args.check_resolution}

    # 1) Quick length estimates for choosing decoys.
    t0 = time.time()
    est_tasks = [task(f"S>{g}", start, goals[g], "TRRT", args.estimate_time) for g in labels]
    est_tasks += [task(f"{a}>{b}", goals[a], goals[b], "TRRT", args.estimate_time) for a in labels for b in labels if a != b]
    est = _run(est_tasks, args.workers)
    L = {k: (v["length"] if v["solved"] else float("inf")) for k, v in est.items()}
    print(f"estimates: {len(est)} TRRT plans in {time.time() - t0:.0f}s")

    decoys = {}
    for g in labels:
        options = []
        for d in labels:
            if d == g:
                continue
            ratio = (L[f"S>{d}"] + L[f"{d}>{g}"]) / L[f"S>{g}"]
            options.append((ratio, d))
        options.sort()
        eligible = [o for o in options if o[0] >= args.min_detour] or options[-1:]
        ratio, d = eligible[0]
        via = _valid_via(scene_id, np.array(goals[d], float), np.array(goals[g], float), args.via_offset)
        decoys[g] = {"decoy": d, "estimated_ratio": round(ratio, 3), "via": via,
                     "candidates": [{"decoy": dd, "estimated_ratio": round(rr, 3)} for rr, dd in options]}
        print(f"  {g}: decoy {d} (estimated ratio {ratio:.2f})")

    # 2) RRT* runs: optimal paths and the two legs of every detour, all in parallel.
    t0 = time.time()
    main_tasks = [task(f"opt:{g}", start, goals[g], "RRTstar", args.time) for g in labels]
    for g in labels:
        via = decoys[g]["via"]
        main_tasks.append(task(f"leg1:{g}", start, via, "RRTstar", args.time))
        main_tasks.append(task(f"leg2:{g}", via, goals[g], "RRTstar", args.time))
    print(f"running {len(main_tasks)} RRT* plans of {args.time:.0f}s on {min(args.workers, len(main_tasks))} workers ...")
    res = _run(main_tasks, args.workers)
    print(f"done in {time.time() - t0:.0f}s")

    # 3) Write the dataset.
    ds_id = args.id or args.out.name
    problems_dir = args.out / "problems"
    problems_dir.mkdir(parents=True, exist_ok=True)
    index = []
    for g in labels:
        opt = res[f"opt:{g}"]
        l1, l2 = res[f"leg1:{g}"], res[f"leg2:{g}"]
        det_poses = l1["poses"] + l2["poses"][1:]  # legs share the via pose
        det_len = l1["length"] + l2["length"]
        det_pos_len = l1["position_length"] + l2["position_length"]
        problems = [
            {
                "id": f"{g}_optimal", "goal": g, "kind": "optimal",
                "solved": opt["solved"] and opt["exact"],
                "length": opt["length"], "position_length": opt["position_length"],
                "path": opt["poses"],
                "generator": {k: opt[k] for k in ("planner", "time_limit", "simplify", "check_resolution", "seed", "planning_time")},
            },
            {
                "id": f"{g}_detour", "goal": g, "kind": "detour",
                "solved": all(x["solved"] and x["exact"] for x in (l1, l2)),
                "length": det_len, "position_length": det_pos_len,
                "length_ratio_to_optimal": det_len / opt["length"] if opt["solved"] else None,
                "path": det_poses,
                "via": {"decoy": decoys[g]["decoy"], "pose": decoys[g]["via"], "path_index": len(l1["poses"]) - 1},
                "decoy_selection": {"estimated_ratio": decoys[g]["estimated_ratio"], "candidates": decoys[g]["candidates"]},
                "generator": {"legs": [{k: x[k] for k in ("planner", "time_limit", "simplify", "check_resolution", "seed", "planning_time")} for x in (l1, l2)]},
            },
        ]
        for p in problems:
            p["dense_check"] = {"step": 2.0, "invalid_points": _dense_invalid(scene_id, p["path"])}
            (problems_dir / f"{p['id']}.json").write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
            index.append({k: p[k] for k in ("id", "goal", "kind", "solved", "length")}
                         | {"states": len(p["path"]), "collision_free": p["dense_check"]["invalid_points"] == 0})

    dataset = {
        "id": ds_id,
        "scene": scene_id,
        "goalset": gs["id"],
        "title": f"Observed paths for {gs['id']}: RRT* optimal and decoy detour per goal",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": {
            "tool": "gr_server.tools.generate_paths",
            "rrtstar_time_limit": args.time, "simplify": True, "check_resolution": args.check_resolution,
            "decoy_estimate": {"planner": "TRRT", "time_limit": args.estimate_time},
            "min_detour_ratio": args.min_detour, "via_offset": args.via_offset, "base_seed": args.seed,
            "note": "Time-limited planners are not reproducible from seeds; the stored paths are the dataset.",
        },
        "problems": index,
    }
    (args.out / "dataset.json").write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
    for p in index:
        print(f"  {p['id']:12s} solved={p['solved']} collision_free={p['collision_free']} length={p['length']:.1f} states={p['states']}")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
