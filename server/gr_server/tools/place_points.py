"""Place points in a scene for a point-set goal set (every point is a start and a goal).

Starts from the points of existing goal sets (kept as they are), then adds:
  --spread N   points spread out by farthest-point sampling over collision-free
               grid positions with clearance, on the levels' flying heights;
  --cluster N  points close to existing ones (`--cluster-distance` units away, same
               height), so that heading to either looks equally plausible.

Positions are estimates: the 2017 paper does not give its points' coordinates.
They can be edited by hand afterwards; the dataset must then be regenerated.

Usage:
  uv run python -m gr_server.tools.place_points OUT.json --id ID --title TITLE
      [--base GOALSET.json ...] [--spread 4] [--cluster 9] [--seed 2017]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np


def _clear(scene, p, clearance: float) -> bool:
    offsets = [(0, 0, 0)] + [tuple(clearance * s * e) for e in np.eye(3) for s in (1, -1)]
    return all(scene.is_valid((*(np.asarray(p) + o), 0.0, 0.0, 0.0, 1.0)) for o in offsets)


REACH_SOURCES = 3


def _reachable(scene_id: str, cands, poses, seed: int) -> list[float]:
    """Fraction of 1 s TRRT plans that connect each candidate with existing points, both ways."""
    import multiprocessing as mp

    from .generate_paths import _plan_task

    rng = np.random.default_rng(seed)
    tasks = []
    for ci, c in enumerate(cands):
        cpose = [float(v) for v in c] + [0.0, 0.0, 0.0, 1.0]
        for k, j in enumerate(rng.choice(len(poses), size=min(REACH_SOURCES, len(poses)), replace=False)):
            for a, b in ((poses[j], cpose), (cpose, poses[j])):
                tasks.append({"key": f"{ci}:{k}:{len(tasks)}", "scene": scene_id, "start": a, "goal": b, "planner": "TRRT",
                              "time": 1.0, "simplify": False, "seed": seed * 1000 + len(tasks), "check_resolution": 0.01})
    with mp.get_context("fork").Pool(min(len(tasks), max(1, (os.cpu_count() or 2) - 2)), maxtasksperchild=1) as pool:
        res = pool.map(_plan_task, tasks, chunksize=1)
    ok = [0] * len(cands)
    n = [0] * len(cands)
    for r in res:
        ci = int(r["key"].split(":")[0])
        ok[ci] += r["solved"] and r["exact"]
        n[ci] += 1
    return [o / m for o, m in zip(ok, n)]


def main() -> None:
    from ..engine.scene import load_scene

    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--scene", default="cubicles")
    ap.add_argument("--base", type=Path, action="append", default=[], help="goal set(s) whose points are kept")
    ap.add_argument("--spread", type=int, default=0)
    ap.add_argument("--cluster", type=int, default=0)
    ap.add_argument("--cluster-distance", type=float, default=50.0)
    ap.add_argument("--clearance", type=float, default=15.0)
    ap.add_argument("--heights", type=float, nargs="+", default=[70.57, -60.77],
                    help="flying heights to place points at (default: the 2016 start height above and below the slab)")
    ap.add_argument("--grid", type=float, default=20.0)
    ap.add_argument("--reach", type=float, default=0.8,
                    help="minimum fraction of 1 s TRRT plans that must connect a spread point with existing points")
    ap.add_argument("--seed", type=int, default=2017)
    args = ap.parse_args()

    scene = load_scene(args.scene)
    rng = np.random.default_rng(args.seed)
    points: list[dict] = []
    provenance: list[str] = []

    for path in args.base:
        gs = json.loads(path.read_text(encoding="utf-8"))
        items = gs.get("points") or [{**gs["start"], "label": "start"}, *gs["goals"]]
        for it in items:
            note = it.get("note", "") if gs.get("points") else f"{gs['id']} {it['label']}" + (f": {it['note']}" if it.get("note") else "")
            points.append({"pose": list(it["pose"]), "note": note})
        provenance.append(f"{len(items)} points kept from goal set {gs['id']}.")

    def pos(p):
        return np.asarray(p["pose"][:3], dtype=float)

    if args.spread:
        lo, hi = scene.bounds_min, scene.bounds_max
        xs = np.arange(lo[0] + args.grid / 2, hi[0], args.grid)
        ys = np.arange(lo[1] + args.grid / 2, hi[1], args.grid)
        cands = np.array([(x, y, z) for z in args.heights for x in xs for y in ys])
        cands = cands[[_clear(scene, c, args.clearance) for c in cands]]
        rejected = 0
        for _ in range(args.spread):
            existing = np.array([pos(p) for p in points]) if points else cands[:1]
            d = np.linalg.norm(cands[:, None, :] - existing[None, :, :], axis=2).min(axis=1)
            while True:
                top = np.argsort(-d)[:8]
                ok = _reachable(args.scene, [cands[i] for i in top], [p["pose"] for p in points], args.seed + rejected)
                good = [i for i, r in zip(top, ok) if r >= args.reach]
                if good:
                    break
                d[top] = -1  # all eight unreachable: try the next ones
                rejected += len(top)
            i = good[0]
            c = cands[i]
            rejected += list(top).index(i)
            points.append({"pose": [round(float(v), 2) for v in c] + [0, 0, 0, 1],
                           "note": f"Spread point ({'upper' if c[2] > 0 else 'lower'} level), {d[i]:.0f} units from the nearest other point."})
            cands = np.delete(cands, i, axis=0)
        provenance.append(
            f"{args.spread} points added by farthest-point sampling over a {args.grid:g}-unit grid of collision-free positions "
            f"at heights {', '.join(f'{h:g}' for h in args.heights)}, with {args.clearance:g} units of clearance along each axis.")
        provenance.append(
            f"A candidate is kept only if TRRT, with the recognizer's 1 s limit, connects it to and from existing points in at "
            f"least {args.reach:.0%} of {2 * REACH_SOURCES} tries ({rejected} farther candidates were rejected as hard to reach).")

    if args.cluster:
        anchors = list(range(len(points)))
        rng.shuffle(anchors)
        added = 0
        for i in anchors:
            if added == args.cluster:
                break
            base = pos(points[i])
            for ang in rng.permutation(np.linspace(0, 2 * np.pi, 24, endpoint=False)):
                c = base + args.cluster_distance * np.array([np.cos(ang), np.sin(ang), 0.0])
                others = np.array([pos(p) for j, p in enumerate(points) if j != i])
                if _clear(scene, c, args.clearance) and np.linalg.norm(others - c, axis=1).min() > args.cluster_distance * 0.9:
                    points.append({"pose": [round(float(v), 2) for v in c] + [0, 0, 0, 1], "near": i,
                                   "note": f"Clustered: {args.cluster_distance:g} units from point {i + 1}."})
                    added += 1
                    break
        if added < args.cluster:
            raise SystemExit(f"Placed only {added} of {args.cluster} clustered points")
        provenance.append(
            f"{args.cluster} clustered points, each {args.cluster_distance:g} units from a randomly chosen existing point "
            f"(seed {args.seed}), at the same height, in a direction with {args.clearance:g} units of clearance.")

    provenance.append("All rotations are identity. Coordinates are estimates: the paper does not publish its points.")
    out = {
        "id": args.id,
        "scene": args.scene,
        "title": args.title,
        "provenance": provenance,
        "points": [{"label": str(i + 1), "pose": p["pose"], "note": p["note"]} for i, p in enumerate(points)],
    }
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for p in out["points"]:
        print(f"  {p['label']:>3} {p['pose'][:3]}  {p['note']}", flush=True)
    os._exit(0)  # skip interpreter shutdown (see engine.clean_exit)


if __name__ == "__main__":
    main()
