"""Generate observed paths between every ordered pair of a point-set goal set.

For a goal set with `points`, every point is a start and every other point a
goal: each ordered pair (a, b) gets `--per-pair` RRT* paths from a to b. This is
the 2017 paper's setup (11 points, two paths per pair, RRT* for 5 minutes).

`--reuse DATASET` takes paths from another pair dataset whose points have the
same poses, up to `--per-pair` per pair (the clustered set reuses one of the
scattered set's two paths for each of its original pairs).

Problems are written as they finish, and existing problem files are kept, so an
interrupted run can be resumed by running the same command again.

`--replan-failed` re-runs the collision check on the problems already present
and plans again any that are unsolved or touch an obstacle, with a new seed
(base seed + 1,000,000 × attempt; the attempt is stored in the problem).

Usage:
  uv run python -m gr_server.tools.generate_pair_paths GOALSET OUT_DIR
      [--per-pair 2] [--time 300] [--reuse DATASET_DIR] [--workers N] [--seed 2017] [--replan-failed]
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import string
import time
from datetime import datetime, timezone
from pathlib import Path

from .generate_paths import _dense_invalid, _plan_task

GEN_KEYS = ("planner", "time_limit", "simplify", "check_resolution", "seed", "planning_time")


def problem_id(a: str, b: str, k: int) -> str:
    return f"{a}_to_{b}_{string.ascii_lowercase[k]}"


def _index_entry(p: dict) -> dict:
    return {k: p[k] for k in ("id", "start", "goal", "kind", "solved", "length")} | {
        "states": len(p["path"]),
        "collision_free": p["dense_check"]["invalid_points"] == 0,
    }


def _finish(task_result: dict, meta: dict, scene_id: str, out_dir: Path) -> dict:
    r = task_result
    p = {
        "id": meta["id"], "start": meta["start"], "goal": meta["goal"], "kind": "rrtstar",
        "solved": r["solved"] and r["exact"],
        "length": r["length"], "position_length": r["position_length"],
        "path": r["poses"],
        "generator": {k: r[k] for k in GEN_KEYS},
    }
    if meta.get("attempt"):
        p["attempt"] = meta["attempt"]
    p["dense_check"] = {"step": 2.0, "invalid_points": _dense_invalid(scene_id, p["path"])}
    (out_dir / "problems" / f"{p['id']}.json").write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
    return p


def _worker(task: dict) -> dict:
    # Plan, then collision-check and write the problem in the same (forked) process.
    r = _plan_task(task)
    p = _finish(r, task["meta"], task["scene"], Path(task["out"]))
    return _index_entry(p)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("goalset", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--id", default=None, help="dataset id (default: out dir name)")
    ap.add_argument("--per-pair", type=int, default=2)
    ap.add_argument("--time", type=float, default=300.0, help="RRT* time limit per path, seconds")
    ap.add_argument("--check-resolution", type=float, default=0.002)
    ap.add_argument("--reuse", type=Path, action="append", default=[], help="pair dataset(s) to take paths from")
    ap.add_argument("--seed", type=int, default=2017)
    ap.add_argument("--replan-failed", action="store_true",
                    help="re-check present problems and replan the unsolved or colliding ones")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()

    gs = json.loads(args.goalset.read_text(encoding="utf-8"))
    if "points" not in gs:
        raise SystemExit("The goal set has no 'points' (it is a start + goals set)")
    scene_id = gs["scene"]
    pts = {p["label"]: p["pose"] for p in gs["points"]}
    (args.out / "problems").mkdir(parents=True, exist_ok=True)

    # Paths available for reuse, keyed by the (start pose, goal pose) they connect.
    reusable: dict[tuple, list[dict]] = {}
    for ds_dir in args.reuse:
        for f in sorted((ds_dir / "problems").glob("*.json")):
            p = json.loads(f.read_text(encoding="utf-8"))
            key = (tuple(p["path"][0][:3]), tuple(p["path"][-1][:3]))
            reusable.setdefault(key, []).append(p | {"reused_from": {"dataset": ds_dir.name, "problem": p["id"]}})

    index: dict[str, dict] = {}
    tasks: list[dict] = []
    reused = 0
    labels = list(pts)
    for a in labels:
        for b in labels:
            if a == b:
                continue
            pool = reusable.get((tuple(round(v, 4) for v in pts[a][:3]), tuple(round(v, 4) for v in pts[b][:3])), [])
            for k in range(args.per_pair):
                pid = problem_id(a, b, k)
                path = args.out / "problems" / f"{pid}.json"
                seed = args.seed + labels.index(a) * 10_000 + labels.index(b) * 100 + k
                attempt = 0
                if path.is_file():
                    p = json.loads(path.read_text(encoding="utf-8"))
                    if args.replan_failed:
                        invalid = _dense_invalid(scene_id, p["path"])
                        if invalid != p["dense_check"]["invalid_points"]:
                            p["dense_check"]["invalid_points"] = invalid
                            path.write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
                    if not args.replan_failed or (p["solved"] and p["dense_check"]["invalid_points"] == 0):
                        index[pid] = _index_entry(p)
                        continue
                    attempt = p.get("attempt", 0) + 1
                    print(f"  replanning {pid} (attempt {attempt}): solved={p['solved']} "
                          f"colliding points={p['dense_check']['invalid_points']}", flush=True)
                elif k < len(pool):
                    p = pool[k] | {"id": pid, "start": a, "goal": b}
                    path.write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
                    index[pid] = _index_entry(p)
                    reused += 1
                    continue
                seed += 1_000_000 * attempt
                tasks.append({
                    "key": pid, "scene": scene_id, "start": pts[a], "goal": pts[b], "planner": "RRTstar",
                    "time": args.time, "simplify": True, "seed": seed, "check_resolution": args.check_resolution,
                    "meta": {"id": pid, "start": a, "goal": b, "attempt": attempt}, "out": str(args.out),
                })
    print(f"{len(index)} problems present ({reused} reused), {len(tasks)} to plan "
          f"({args.time:.0f}s each on {min(args.workers, max(1, len(tasks)))} workers)", flush=True)

    t0 = time.time()
    if tasks:
        # fork + one task per process: OMPL's seed is per process, and workers skip its shutdown crash.
        ctx = mp.get_context("fork")
        with ctx.Pool(processes=min(args.workers, len(tasks)), maxtasksperchild=1) as pool:
            for i, entry in enumerate(pool.imap_unordered(_worker, tasks, chunksize=1), 1):
                index[entry["id"]] = entry
                print(f"  [{i}/{len(tasks)}] {entry['id']} solved={entry['solved']} "
                      f"length={entry['length']:.1f} states={entry['states']} ({time.time() - t0:.0f}s)", flush=True)

    order = {problem_id(a, b, k): n for n, (a, b, k) in enumerate(
        (a, b, k) for a in labels for b in labels if a != b for k in range(args.per_pair))}
    dataset = {
        "id": args.id or args.out.name,
        "scene": scene_id,
        "goalset": gs["id"],
        "title": f"Observed paths for {gs['id']}: {args.per_pair} RRT* path(s) for every ordered pair of points",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": {
            "tool": "gr_server.tools.generate_pair_paths",
            "rrtstar_time_limit": args.time, "simplify": True, "check_resolution": args.check_resolution,
            "per_pair": args.per_pair, "base_seed": args.seed,
            "reused_from": [d.name for d in args.reuse],
            "note": "Time-limited planners are not reproducible from seeds; the stored paths are the dataset. "
                    "A problem with an 'attempt' was replanned because an earlier path was unsolved or touched an obstacle.",
        },
        "problems": sorted(index.values(), key=lambda p: order[p["id"]]),
    }
    (args.out / "dataset.json").write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
    bad = [p["id"] for p in dataset["problems"] if not p["solved"]]
    hit = [p["id"] for p in dataset["problems"] if not p["collision_free"]]
    print(f"wrote {args.out}: {len(dataset['problems'])} problems, unsolved: {bad or 'none'}, "
          f"colliding: {hit or 'none'}", flush=True)


if __name__ == "__main__":
    main()
