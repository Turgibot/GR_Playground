"""Generate detour paths for every ordered pair of a point-set goal set: agents that do not go straight to their goal.

Two problems per ordered pair (start a, goal b):

  {a}_to_{b}_via{d}  via another goal: the agent heads to within `--via-offset` units of a decoy
                     d (another candidate goal), then on to b. The decoy is the point whose route
                     a -> d -> b is the shortest that is still at least `--min-detour` times the
                     direct route (the most plausible misleading detour). This is the 2016 paper's
                     kind of detour, for every pair.
  {a}_to_{b}_wp      via a random waypoint: a collision-free point at least `--away` units from
                     every candidate goal, chosen so that a -> w -> b is about `--target` times the
                     direct route (between `--ratio-min` and `--ratio-max` if any candidate is).

Route lengths for choosing decoys and waypoints are estimated with quick TRRT plans. Each final
path is two RRT* legs (start -> via point, via point -> goal), joined at the via point. The problem
records where the via point lies along the path (`detour.via_s`), so recovery after the detour
can be measured.

Legs are written as they finish (OUT/legs), so an interrupted run resumes by running the same command.

Usage:
  uv run python -m gr_server.tools.generate_detour_paths GOALSET OUT_DIR
      [--time 30] [--seed 5000] [--workers N] [--reference DATASET_DIR]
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

from .generate_paths import _dense_invalid, _plan_task, _run, _valid_via


def _arc(path: np.ndarray) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path[:, :3], axis=0), axis=1))]


def _leg_worker(task: dict) -> dict:
    out = Path(task["legs_dir"]) / f"{task['key']}.json"
    r = _plan_task(task)
    out.write_text(json.dumps(r) + "\n", encoding="utf-8")
    return {"key": task["key"], "solved": r["solved"] and r["exact"], "length": r["position_length"]}


def _candidates(scene, pts: dict, n: int, away: float, rng: np.random.Generator) -> np.ndarray:
    """Random collision-free positions (identity rotation) at least `away` from every point."""
    lo, hi = np.asarray(scene.bounds_min), np.asarray(scene.bounds_max)
    P = np.array([p[:3] for p in pts.values()])
    out = []
    while len(out) < n:
        x = rng.uniform(lo, hi)
        if np.min(np.linalg.norm(P - x, axis=1)) < away:
            continue
        pose = (*x, 0.0, 0.0, 0.0, 1.0)
        if scene.is_valid(pose):
            out.append(pose)
    return np.array(out)


def main() -> None:
    from ..engine.scene import load_scene  # fcl only; OMPL is imported in the forked workers

    ap = argparse.ArgumentParser()
    ap.add_argument("goalset", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--id", default=None)
    ap.add_argument("--time", type=float, default=30.0, help="RRT* time limit per leg, seconds")
    ap.add_argument("--estimate-time", type=float, default=1.0, help="TRRT limit for length estimates, seconds")
    ap.add_argument("--min-detour", type=float, default=1.25, help="via-goal: shortest decoy route at least this x direct")
    ap.add_argument("--via-offset", type=float, default=40.0)
    ap.add_argument("--target", type=float, default=1.45, help="waypoint: aim for this x direct")
    ap.add_argument("--ratio-min", type=float, default=1.3)
    ap.add_argument("--ratio-max", type=float, default=1.6)
    ap.add_argument("--away", type=float, default=100.0, help="waypoint: at least this far from every point")
    ap.add_argument("--pool", type=int, default=600, help="random waypoint candidates")
    ap.add_argument("--per-pair", type=int, default=6, help="waypoint candidates estimated per pair")
    ap.add_argument("--reference", type=Path, default=None,
                    help="pair dataset whose paths give the direct route length (default: the TRRT estimate)")
    ap.add_argument("--check-resolution", type=float, default=0.002)
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()

    gs = json.loads(args.goalset.read_text(encoding="utf-8"))
    if "points" not in gs:
        raise SystemExit("The goal set has no 'points'")
    scene_id = gs["scene"]
    scene = load_scene(scene_id)
    pts = {p["label"]: p["pose"] for p in gs["points"]}
    labels = list(pts)
    pairs = [(a, b) for a in labels for b in labels if a != b]
    (args.out / "problems").mkdir(parents=True, exist_ok=True)
    (args.out / "legs").mkdir(exist_ok=True)
    plan_file = args.out / "plan.json"
    seed = iter(range(args.seed, args.seed + 10_000_000))
    rng = np.random.default_rng(args.seed)
    t0 = time.time()

    def est_task(key, a, b):
        return {"key": key, "scene": scene_id, "start": list(a), "goal": list(b), "planner": "TRRT",
                "time": args.estimate_time, "simplify": True, "seed": next(seed), "check_resolution": args.check_resolution}

    if plan_file.is_file():
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
        print(f"using the detour plan in {plan_file}", flush=True)
    else:
        # 1) Direct and decoy route estimates between all points.
        est = _run([est_task(f"{a}>{b}", pts[a], pts[b]) for a, b in pairs], args.workers)
        L = {k: (v["position_length"] if v["solved"] and v["exact"] else float("inf")) for k, v in est.items()}
        direct = dict(L)
        if args.reference:
            for f in (args.reference / "problems").glob("*.json"):
                p = json.loads(f.read_text(encoding="utf-8"))
                k = f"{p['start']}>{p['goal']}"
                direct[k] = min(direct.get(k, float("inf")), p["position_length"])
        print(f"estimated {len(est)} direct routes ({time.time() - t0:.0f}s)", flush=True)

        # 2) Waypoint candidates: a shortlist per pair by straight-line ratio, then TRRT estimates.
        cands = _candidates(scene, pts, args.pool, args.away, rng)
        short: dict[tuple, list[int]] = {}
        legs_needed: set[tuple[str, int]] = set()
        for a, b in pairs:
            d = direct[f"{a}>{b}"]
            line = (np.linalg.norm(cands[:, :3] - np.array(pts[a][:3]), axis=1)
                    + np.linalg.norm(cands[:, :3] - np.array(pts[b][:3]), axis=1)) / d
            ok = np.where(line <= args.ratio_max)[0]
            # straight lines underestimate routes around walls: aim the shortlist a little below the target
            pick = ok[np.argsort(np.abs(line[ok] - (args.target - 0.15)))][: args.per_pair] if len(ok) else np.argsort(line)[: args.per_pair]
            short[(a, b)] = [int(i) for i in pick]
            legs_needed |= {(a, int(i)) for i in pick} | {(b, int(i)) for i in pick}
        est2 = _run([est_task(f"{p}>w{i}", pts[p], cands[i]) for p, i in legs_needed], args.workers)
        W = {k: (v["position_length"] if v["solved"] and v["exact"] else float("inf")) for k, v in est2.items()}
        print(f"estimated {len(est2)} waypoint legs ({time.time() - t0:.0f}s)", flush=True)

        plan = {}
        for a, b in pairs:
            d = direct[f"{a}>{b}"]
            # via another goal
            routes = {c: (L[f"{a}>{c}"] + L[f"{c}>{b}"]) / d for c in labels if c not in (a, b)}
            ok = {c: r for c, r in routes.items() if args.min_detour <= r < float("inf")}
            decoy = min(ok, key=ok.get) if ok else max((c for c in routes if routes[c] < float("inf")), key=routes.get)
            via = _valid_via(scene_id, np.array(pts[decoy]), np.array(pts[b]), args.via_offset)
            plan[f"{a}_to_{b}_via{decoy}"] = {"start": a, "goal": b, "kind": "via_goal", "decoy": decoy, "via": via,
                                                "estimated_ratio": round(routes[decoy], 3)}
            # via a random waypoint
            ratios = {i: (W[f"{a}>w{i}"] + W[f"{b}>w{i}"]) / d for i in short[(a, b)]}
            inband = {i: r for i, r in ratios.items() if args.ratio_min <= r <= args.ratio_max}
            pool = inband or {i: r for i, r in ratios.items() if r < float("inf")}
            i = min(pool, key=lambda j: abs(pool[j] - args.target))
            plan[f"{a}_to_{b}_wp"] = {"start": a, "goal": b, "kind": "waypoint", "decoy": None,
                                      "via": [round(float(v), 3) for v in cands[i]], "estimated_ratio": round(ratios[i], 3)}
        for v in plan.values():
            v["direct_estimate"] = round(direct[f"{v['start']}>{v['goal']}"], 3)
        plan_file.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8")

    # 3) RRT* legs: start -> via, via -> goal.
    tasks = []
    for n, (pid, v) in enumerate(plan.items()):
        for leg, (a, b) in enumerate([(pts[v["start"]], v["via"]), (v["via"], pts[v["goal"]])]):
            key = f"{pid}.{leg}"
            if (args.out / "legs" / f"{key}.json").is_file():
                continue
            tasks.append({"key": key, "scene": scene_id, "start": list(a), "goal": list(b), "planner": "RRTstar",
                          "time": args.time, "simplify": True, "seed": args.seed + 100_000 + 2 * n + leg,
                          "check_resolution": args.check_resolution, "legs_dir": str(args.out / "legs")})
    print(f"{len(plan)} detour problems, {len(tasks)} RRT* legs to plan ({args.time:.0f}s each)", flush=True)
    if tasks:
        with mp.get_context("fork").Pool(min(args.workers, len(tasks)), maxtasksperchild=1) as pool:
            for i, r in enumerate(pool.imap_unordered(_leg_worker, tasks, chunksize=1), 1):
                print(f"  [{i}/{len(tasks)}] {r['key']} solved={r['solved']} length={r['length']:.1f} "
                      f"({time.time() - t0:.0f}s)", flush=True)

    # 4) Join the legs into problems.
    index = []
    for pid, v in plan.items():
        legs = [json.loads((args.out / "legs" / f"{pid}.{k}.json").read_text(encoding="utf-8")) for k in (0, 1)]
        solved = all(l["solved"] and l["exact"] for l in legs)
        path = np.array(legs[0]["poses"] + legs[1]["poses"][1:]) if solved else np.array(legs[0]["poses"])
        arc = _arc(path)
        via_s = float(_arc(np.array(legs[0]["poses"]))[-1])
        p = {
            "id": pid, "start": v["start"], "goal": v["goal"], "kind": f"detour_{v['kind']}", "solved": solved,
            "length": float(arc[-1]), "position_length": float(arc[-1]),
            "path": path.round(4).tolist(),
            "detour": {"kind": v["kind"], "decoy": v["decoy"], "via": v["via"], "via_s": round(via_s, 3),
                       "via_fraction": round(via_s / arc[-1], 4) if arc[-1] else None,
                       "estimated_ratio": v["estimated_ratio"], "direct_estimate": v["direct_estimate"],
                       "ratio": round(float(arc[-1]) / v["direct_estimate"], 3)},
            "generator": {"planner": "RRTstar", "time_limit": args.time, "simplify": True,
                          "check_resolution": args.check_resolution, "seeds": [l["seed"] for l in legs],
                          "planning_time": sum(l["planning_time"] for l in legs)},
        }
        p["dense_check"] = {"step": 2.0, "invalid_points": _dense_invalid(scene_id, p["path"]) if solved else None}
        (args.out / "problems" / f"{pid}.json").write_text(json.dumps(p, indent=1) + "\n", encoding="utf-8")
        index.append({k: p[k] for k in ("id", "start", "goal", "kind", "solved", "length")} | {
            "states": len(p["path"]), "collision_free": p["dense_check"]["invalid_points"] == 0,
            "detour_ratio": p["detour"]["ratio"], "decoy": v["decoy"]})

    dataset = {
        "id": args.id or args.out.name, "scene": scene_id, "goalset": gs["id"],
        "title": f"Detour paths for {gs['id']}: via another goal and via a random waypoint, for every ordered pair",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": {"tool": "gr_server.tools.generate_detour_paths", "rrtstar_time_limit_per_leg": args.time,
                      "min_detour": args.min_detour, "via_offset": args.via_offset, "target": args.target,
                      "ratio_band": [args.ratio_min, args.ratio_max], "away": args.away, "base_seed": args.seed,
                      "reference": args.reference.name if args.reference else None,
                      "note": "Time-limited planners are not reproducible from seeds; the stored paths are the dataset."},
        "problems": index,
    }
    (args.out / "dataset.json").write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
    ratios = [p["detour_ratio"] for p in index if p["solved"]]
    bad = [p["id"] for p in index if not p["solved"]]
    hit = [p["id"] for p in index if p["solved"] and not p["collision_free"]]
    print(f"wrote {args.out}: {len(index)} problems; detour ratio {np.min(ratios):.2f}-{np.max(ratios):.2f} "
          f"(median {np.median(ratios):.2f}); unsolved: {bad or 'none'}; colliding: {hit or 'none'} "
          f"({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
