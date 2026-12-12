"""Geodesic-field goal recognition: online recognition without a planner, instrumented.

Instead of planning from each observation to each goal, a distance field d_g is
built once per goal over the scene's free space (engine/fields.py), so the cost
from any point to g is a lookup. Each observation then adds evidence against
every goal from how the agent's last step changed its distance to that goal:
with s the step length and Δ_g = d_g(o) − d_g(o_prev),

  cost_difference   e = s + Δ_g   (the extra length the step spends with respect
                    to g). Summed over the steps this is cost(prefix) + d_g(o) − d_g(I),
                    the cost difference of Ramírez & Geffner (2010) and Masters &
                    Sardina (2017), here with costs from the field instead of plans.
  heading           e = s · θ_g, θ_g = arccos(−Δ_g / s): the angle between the step and
                    the shortest way to g. For small angles the cost difference grows
                    as s·θ²/2, so goals in nearly the same direction stay almost tied
                    for long; the angle itself separates them sooner.

P(g|O) ∝ exp(−E_g / τ), with E_g the summed evidence; the ranking does not depend on τ.

The run makes no planner calls. Its planning time is the time spent building
the free space and the goals' fields in this run, plus reading them.
"""

from __future__ import annotations

import math
import time
from typing import Callable

import numpy as np

from .base import Context, Emitter, line_dicts, plan_record

TITLE = "Geodesic-field goal recognition (no planner)"

OPTIONS = {
    "evidence": [
        {"id": "cost_difference", "label": "Cost difference: s + Δ_g"},
        {"id": "heading", "label": "Heading: s · angle to the shortest way to g"},
    ],
}

PRESETS = [
    {"id": "cost_difference", "label": "Field · cost difference", "options": {"evidence": "cost_difference"}},
    {"id": "heading", "label": "Field · heading", "options": {"evidence": "heading"}},
]

VIEW = {
    "scalars": [
        {"key": "t", "label": "t", "kind": "int", "of": "T", "title": "Observations seen so far"},
        {"key": "observation", "label": "o", "kind": "pose"},
        {"key": "upsilon", "label": "υ", "kind": "goal", "title": "The top-ranked goal"},
        {"key": "step", "label": "s", "kind": "num", "title": "Length of the step from the previous observation (or I) to o"},
        {"key": "g", "label": "g", "kind": "goal"},
    ],
    "columns": [
        {"key": "d_start", "label": "d_g(I)", "title": "Shortest distance from I to g (field)", "kind": "num", "static": True},
        {"key": "d_obs", "label": "d_g(o)", "title": "Shortest distance from o to g (field)", "kind": "num"},
        {"key": "delta", "label": "Δ_g", "title": "Change of the distance to g over the last step", "kind": "num"},
        {"key": "theta", "label": "θ_g", "title": "Angle between the step and the shortest way to g", "kind": "angle",
         "when": {"evidence": "heading"}},
        {"key": "E", "label": "E_g", "title": "Evidence against g, summed over the steps", "kind": "num"},
        {"key": "P", "label": "P", "kind": "p"},
        {"key": "rank", "label": "rank", "kind": "int"},
    ],
}

GOAL_LOOP = {3, 4, 5, 9, 10, 11, 12, 14}

DEFAULT_VOXEL = 4.0
DEFAULT_CLEARANCE = 12.0
DEFAULT_TEMPERATURE = 10.0


def _check(cfg: dict) -> None:
    for key, opts in OPTIONS.items():
        if cfg.get(key) not in {o["id"] for o in opts}:
            raise ValueError(f"Unknown {key} {cfg.get(key)!r}; known: {[o['id'] for o in opts]}")


def run_tag(cfg: dict) -> str:
    return cfg["evidence"]


def pseudocode(cfg: dict) -> list[dict]:
    _check(cfg)
    h = float(cfg.get("field_voxel", DEFAULT_VOXEL))
    r = float(cfg.get("field_clearance", DEFAULT_CLEARANCE))
    evidence = {
        "cost_difference": "return s + Δ",
        "heading": "return s · arccos(−Δ / s)",
    }[cfg["evidence"]]
    lines = [
        (1, 0, f"F ← free voxels ({h:g} units) at least {r:g} from every wall"),
        (2, 0, "o_prev ← I"),
        (3, 0, "for all g ∈ G do"),
        (4, 1, "d_g ← geodesic distance to g over F (fast marching)"),
        (5, 1, "E_g ← 0"),
        (6, 0, "while new o ∈ O available do"),
        (7, 1, "s ← |o − o_prev|"),
        (8, 1, "for all g ∈ G do"),
        (9, 2, "Δ_g ← d_g(o) − d_g(o_prev)"),
        (10, 2, "E_g ← E_g + evidence(s, Δ_g)"),
        (11, 1, "for all g ∈ G do"),
        (12, 2, "P(g|O) ← η · exp(−E_g / τ)"),
        (13, 1, "υ ← argmax_g∈G P(g|O); o_prev ← o"),
        (14, 0, "function evidence(s, Δ)"),
        (15, 1, evidence),
    ]
    return line_dicts(lines, GOAL_LOOP)


def run(ctx: Context, sink: Callable[[dict], None]) -> dict:
    """Run the recognizer, sending events to `sink`. Returns the result summary."""
    from ..fields import FreeSpace, GoalField

    cfg = {"evidence": "cost_difference", **ctx.params}
    _check(cfg)
    if ctx.scene is None:
        raise ValueError("The geodesic-field recognizer needs the scene")
    h = float(cfg.get("field_voxel", DEFAULT_VOXEL))
    r = float(cfg.get("field_clearance", DEFAULT_CLEARANCE))
    tau = float(cfg.get("field_temperature", DEFAULT_TEMPERATURE))
    trace_plans = bool(cfg.get("trace_plans", True))  # the paths drawn in the debugger; batches skip them
    labels = list(ctx.goals)
    order = {g: i for i, g in enumerate(ctx.tie_break or labels)}
    em = Emitter(sink)
    em.emit(None, phase="start", G=list(labels), goal_labels=labels, T=len(ctx.observations), true_goal=ctx.true_goal)

    # Line 1: the free space, once per run.
    em.emit(1)
    space = FreeSpace.build(ctx.scene, h, r, anchors=[ctx.start, *ctx.goals.values()])
    em.planning_time += space.build_time
    em.set("free_voxels", int(space.free.sum()))
    em.emit(2)
    I = np.asarray(ctx.start, dtype=float)
    em.set("observation", [round(float(v), 4) for v in I])

    fields: dict[str, GoalField] = {}
    d_prev: dict[str, float] = {}
    E: dict[str, float] = {}
    for g in labels:
        em.emit(3)
        em.set("g", g)
        em.emit(4)
        fields[g] = GoalField.build(space, ctx.goals[g])
        t0 = time.perf_counter()
        d_prev[g] = float(fields[g].value(I)[0])
        em.planning_time += fields[g].build_time + time.perf_counter() - t0
        em.set_goal(g, "d_start", round(d_prev[g], 4))
        if trace_plans:
            em.plan(plan_record("ideal", g, None, d_prev[g], _poses(fields[g].path_from(I)), source="field"))
        em.emit(5)
        E[g] = 0.0
        em.set_goal(g, "E", 0.0)

    ranks_true: list[int] = []
    rankings: list[list[str]] = []
    prev = I
    for t, o_tuple in enumerate(ctx.observations, start=1):
        o = np.asarray(o_tuple, dtype=float)
        em.emit(6)
        em.set("t", t)
        em.set("observation", [round(float(v), 4) for v in o])
        em.emit(7)
        s = float(np.linalg.norm(o[:3] - prev[:3]))
        em.set("step", round(s, 4))

        t0 = time.perf_counter()
        d_now = {g: float(fields[g].value(o)[0]) for g in labels}
        em.planning_time += time.perf_counter() - t0
        for g in labels:
            em.emit(8)
            em.set("g", g)
            em.emit(9)
            delta = d_now[g] - d_prev[g]
            em.set_goal(g, "d_obs", round(d_now[g], 4))
            em.set_goal(g, "delta", round(delta, 4))
            if trace_plans:
                em.plan(plan_record("suffix", g, t, d_now[g], _poses(fields[g].path_from(o)), source="field"))
            em.emit(10)
            em.emit(15)
            if cfg["evidence"] == "cost_difference":
                e = s + delta
            else:
                theta = math.acos(max(-1.0, min(1.0, -delta / s))) if s > 0 else 0.0
                em.set_goal(g, "theta", round(math.degrees(theta), 2))
                e = s * theta
            E[g] += e
            em.set_goal(g, "E", round(E[g], 4))
            d_prev[g] = d_now[g]

        lo = min(E.values())
        w = {g: math.exp(-(E[g] - lo) / tau) for g in labels}
        total = sum(w.values())
        P = {g: w[g] / total for g in labels}
        for g in labels:
            em.emit(11)
            em.set("g", g)
            em.emit(12)
            em.set_goal(g, "P", round(P[g], 6))

        em.emit(13)
        # rank by evidence (P can underflow to equal zeros far from the top)
        ranking = sorted(labels, key=lambda g: (E[g], order[g]))
        for g in labels:
            em.set_goal(g, "rank", ranking.index(g) + 1)
        em.set("upsilon", ranking[0])
        em.set("ranking", ranking)
        em.set("true_rank", ranking.index(ctx.true_goal) + 1)
        ranks_true.append(ranking.index(ctx.true_goal) + 1)
        rankings.append(ranking)
        prev = o

    em.emit(None, phase="done")
    return {
        "ranks_true": ranks_true,
        "rankings": rankings,
        "planner_calls": 0,
        "planning_time": round(em.planning_time, 4),
        "events": em.seq,
        "pruned": {},
    }


def _poses(pts: np.ndarray) -> np.ndarray:
    """Positions as identity-rotation poses, as plan records carry them."""
    pts = np.asarray(pts, float)
    return np.c_[pts, np.zeros((len(pts), 3)), np.ones(len(pts))]

