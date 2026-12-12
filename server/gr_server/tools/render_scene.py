"""Render a scene and goal set from above, in the layout of Figure 1a of the 2016 paper.

Left: upper level seen from above. Right: lower level seen from below (mirrored
left-right, as in the paper). Optionally plans a path from the start to every
goal and draws it.

Usage:
  uv run python -m gr_server.tools.render_scene GOALSET OUT.png [--paths] [--reference FIG.png] [--seed N]
GOALSET is a path to a goal-set JSON file (scenes/<scene>/goalsets/<id>.json).
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import PolyCollection  # noqa: E402

from ..engine import clean_exit  # noqa: E402
from ..engine.scene import load_scene  # noqa: E402


def draw_level(ax, scene, upper: bool, goalset: dict, paths: dict) -> None:
    lv = scene.definition["levels"]
    tri = scene.env_triangles
    zc = tri[:, :, 2].mean(axis=1)
    if upper:
        sel = zc >= lv["slab_top_z"] - 0.1
        order = np.argsort(zc[sel])  # from above: draw low first, high on top
    else:
        sel = zc <= lv["slab_bottom_z"] + 0.1
        order = np.argsort(-zc[sel])  # from below: draw high first, low on top
    t = tri[sel][order]
    pc = PolyCollection(t[:, :, :2], array=t[:, :, 2].mean(axis=1), cmap="cividis", edgecolors="#00000040", linewidths=0.3)
    ax.add_collection(pc)

    mid = (lv["slab_top_z"] + lv["slab_bottom_z"]) / 2
    on_level = (lambda z: z >= mid) if upper else (lambda z: z <= mid)

    markers = (
        [(p["label"], p["pose"], "#e8590c") for p in goalset["points"]]
        if "points" in goalset
        else [("start", goalset["start"]["pose"], "#1f4fd1")] + [(g["label"], g["pose"], "#e8590c") for g in goalset["goals"]]
    )
    for label, pose, color in markers:
        # Points in the opening between the floors (like 2016's E) are shown in both views.
        visible = on_level(pose[2]) or lv["slab_bottom_z"] < pose[2] < lv["slab_top_z"]
        if not visible:
            continue
        foot = scene.robot_triangles_at(tuple(pose))[:, :, :2]
        ax.add_collection(PolyCollection(foot, facecolors=color, edgecolors=color, alpha=0.85, zorder=5))
        ax.annotate(label, pose[:2], xytext=(14, -14), textcoords="offset points", color=color, fontsize=13, fontweight="bold", zorder=6)

    for label, poses in paths.items():
        if len(poses) == 0:
            continue
        z = poses[:, 2]
        seg = np.where(np.array([on_level(v) for v in z]), poses[:, 1], np.nan)
        ax.plot(poses[:, 0], seg, "-", color="#c92a2a", lw=1.4, alpha=0.8, zorder=4)

    ax.set_xlim(scene.bounds_min[0] - 10, scene.bounds_max[0] + 10)
    ax.set_ylim(scene.bounds_min[1] - 10, scene.bounds_max[1] + 10)
    ax.set_aspect("equal")
    if not upper:
        ax.invert_xaxis()
    ax.set_title("upper level, from above" if upper else "lower level, from below (mirrored)")
    ax.set_xlabel("x")
    ax.set_ylabel("y")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("goalset", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--paths", action="store_true", help="plan start -> each goal (TRRT, 1 s, simplified) and draw it")
    ap.add_argument("--reference", type=Path, help="image to show above the render (e.g. the paper's figure)")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    goalset = json.loads(args.goalset.read_text(encoding="utf-8"))
    scene = load_scene(goalset["scene"])

    paths = {}
    if args.paths and "points" in goalset:
        raise SystemExit("--paths needs a goal set with a start (a point set has none)")
    if args.paths:
        from ..engine.planning import PlannerOptions, plan, seed_process

        seed_process(args.seed)
        for g in goalset["goals"]:
            r = plan(scene, tuple(goalset["start"]["pose"]), tuple(g["pose"]), PlannerOptions("TRRT", 1.0, True))
            print(f"start -> {g['label']}: solved={r.solved} length={r.length:.1f}")
            paths[g["label"]] = r.poses

    rows = 2 if args.reference else 1
    fig = plt.figure(figsize=(15, 7.5 * rows))
    if args.reference:
        ax0 = fig.add_subplot(rows, 1, 1)
        ax0.imshow(mpimg.imread(args.reference))
        ax0.set_title("reference")
        ax0.axis("off")
    ax1 = fig.add_subplot(rows, 2, 2 * rows - 1)
    ax2 = fig.add_subplot(rows, 2, 2 * rows)
    draw_level(ax1, scene, True, goalset, paths)
    draw_level(ax2, scene, False, goalset, paths)
    fig.suptitle(goalset.get("title", goalset["id"]))
    fig.tight_layout()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=80)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
    clean_exit()
