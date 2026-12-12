"""Vector goal recognition (Tesch, Amado & Meneguzzi, ECAI 2024), adapted to the cubicles problems.

Offline, k reference trajectories are planned from the start I to every goal g
(RRT*, 5 s each in the paper). Online, every observation is compared with the
state each reference trajectory is in at the same time, and the mean distance
over the observations so far gives, per trajectory j of goal g (Eqs. 3, 5),

  P(O | m_g,j) = 1 − exp(−1 / D_g,j),  D_g,j = (1/t) Σ_t' |o_t' − m_g,j(τ_t')|
  P(O | M_g)   = (1/k) Σ_j P(O | m_g,j),     P(g | O) = η · P(O | M_g)   (Eq. 6, uniform priors)

Adaptation: the paper's observations carry timestamps and its references are
time-parameterized (polynomial segments at a set speed). The cubicles
observations are points along a path, without times, so the agent is taken to
move at constant speed: τ_t, the time of o_t, is the distance travelled to o_t
(the summed straight steps I → o_1 → … → o_t), and m(τ) is the point at that
arc length along the reference, or its end once the reference is shorter.

The reference trajectories are a dataset (planned once per pair of points,
gr_server.tools.generate_pair_paths), so a run reads them: its planner calls and
planning time are those of the k·|G| plans it uses, all made offline.
"""

from __future__ import annotations

import json
import math
import time
from functools import lru_cache
from typing import Callable

import numpy as np

from ...paths import DATASETS_DIR
from .base import Context, Emitter, line_dicts, plan_record, ranking_of

TITLE = "Vector goal recognition (Tesch, Amado & Meneguzzi 2024)"

OPTIONS = {
    "vector_k": [
        {"id": "1", "label": "k = 1 reference trajectory per goal"},
        {"id": "5", "label": "k = 5 reference trajectories per goal"},
        {"id": "10", "label": "k = 10 reference trajectories per goal"},
    ],
}

PRESETS = [
    {"id": "k1", "label": "Vector · k = 1", "options": {"vector_k": "1"}},
    {"id": "k5", "label": "Vector · k = 5", "options": {"vector_k": "5"}},
    {"id": "k10", "label": "Vector · k = 10", "options": {"vector_k": "10"}},
]

VIEW = {
    "scalars": [
        {"key": "t", "label": "t", "kind": "int", "of": "T", "title": "Observations seen so far"},
        {"key": "observation", "label": "o", "kind": "pose"},
        {"key": "upsilon", "label": "υ", "kind": "goal", "title": "The top-ranked goal"},
        {"key": "tau", "label": "τ", "kind": "num", "title": "Distance travelled to o: its time at constant speed"},
        {"key": "g", "label": "g", "kind": "goal"},
    ],
    "columns": [
        {"key": "dist", "label": "|o − m(τ)|", "title": "Distance from o to the references at time τ (mean over the k)", "kind": "num"},
        {"key": "D", "label": "D_g", "title": "Mean distance over the observations so far (mean over the k)", "kind": "num"},
        {"key": "L", "label": "P(O|M_g)", "title": "Mean over the k references of 1 − exp(−1/D)", "kind": "num"},
        {"key": "P", "label": "P", "kind": "p"},
        {"key": "rank", "label": "rank", "kind": "int"},
    ],
}

GOAL_LOOP = {2, 3, 7, 8, 9, 10, 11}

DEFAULT_REFERENCES = "2017_mor_scattered_vector_refs"


def _check(cfg: dict) -> None:
    for key, opts in OPTIONS.items():
        if str(cfg.get(key)) not in {o["id"] for o in opts}:
            raise ValueError(f"Unknown {key} {cfg.get(key)!r}; known: {[o['id'] for o in opts]}")


def run_tag(cfg: dict) -> str:
    return f"k{cfg['vector_k']}"


def pseudocode(cfg: dict) -> list[dict]:
    _check(cfg)
    k = int(cfg["vector_k"])
    lines = [
        (1, 0, "▷ Offline"),
        (2, 0, "for all g ∈ G do"),
        (3, 1, f"M_g ← {k} trajectories I → g (RRT*), S_g,j ← 0"),
        (4, 0, "▷ Online; τ ← 0, o_prev ← I"),
        (5, 0, "while new o ∈ O available do"),
        (6, 1, "τ ← τ + |o − o_prev|; t ← t + 1"),
        (7, 1, "for all g ∈ G do"),
        (8, 2, "for all m_j ∈ M_g do  S_g,j ← S_g,j + |o − m_j(τ)|"),
        (9, 2, "P(O|M_g) ← (1/k) Σ_j [1 − exp(−t / S_g,j)]"),
        (10, 1, "for all g ∈ G do"),
        (11, 2, "P(g|O) ← η · P(O|M_g)"),
        (12, 1, "υ ← argmax_g∈G P(g|O); o_prev ← o"),
    ]
    return line_dicts(lines, GOAL_LOOP)


def _key(pose) -> tuple:
    return tuple(round(float(v), 3) for v in pose[:3])


@lru_cache(maxsize=4)
def _references(dataset: str) -> dict[tuple, list[dict]]:
    """Reference trajectories of a pair dataset, keyed by (start position, goal position)."""
    out: dict[tuple, list[dict]] = {}
    for f in sorted((DATASETS_DIR / dataset / "problems").glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        if not (p["solved"] and p.get("dense_check", {}).get("invalid_points", 0) == 0):
            continue
        path = np.asarray(p["path"], float)
        out.setdefault((_key(path[0]), _key(path[-1])), []).append(
            {"poses": path, "time": float(p["generator"]["planning_time"]), "id": p["id"]})
    return out


def _at(pts: np.ndarray, arc: np.ndarray, s: float) -> np.ndarray:
    """The point at arc length s along a polyline, its end beyond it."""
    if s >= arc[-1]:
        return pts[-1]
    i = int(np.searchsorted(arc, s, side="right")) - 1
    seg = arc[i + 1] - arc[i]
    u = (s - arc[i]) / seg if seg > 0 else 0.0
    return pts[i] + u * (pts[i + 1] - pts[i])


def run(ctx: Context, sink: Callable[[dict], None]) -> dict:
    cfg = {"vector_k": "1", **ctx.params}
    _check(cfg)
    k = int(cfg["vector_k"])
    dataset = cfg.get("vector_references", DEFAULT_REFERENCES)
    trace_plans = bool(cfg.get("trace_plans", True))
    labels = list(ctx.goals)
    order = {g: i for i, g in enumerate(ctx.tie_break or labels)}
    em = Emitter(sink)
    em.emit(None, phase="start", G=list(labels), goal_labels=labels, T=len(ctx.observations), true_goal=ctx.true_goal)

    refs = _references(dataset)
    em.emit(1)
    M: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    S: dict[str, np.ndarray] = {}
    for g in labels:
        em.emit(2)
        em.set("g", g)
        em.emit(3)
        found = refs.get((_key(ctx.start), _key(ctx.goals[g])), [])
        if len(found) < k:
            raise ValueError(f"{dataset} has {len(found)} reference trajectories from I to {g}; {k} needed")
        M[g] = []
        for r in found[:k]:
            pts = r["poses"][:, :3]
            M[g].append((pts, np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]))
            em.calls += 1
            em.planning_time += r["time"]
            if trace_plans:
                em.plan(plan_record("ideal", g, None, float(M[g][-1][1][-1]), r["poses"], time_s=r["time"], source="reference"))
        S[g] = np.zeros(k)

    em.emit(4)
    prev = np.asarray(ctx.start, float)[:3]
    tau = 0.0
    ranks_true: list[int] = []
    rankings: list[list[str]] = []
    for t, o_tuple in enumerate(ctx.observations, start=1):
        o = np.asarray(o_tuple, float)[:3]
        em.emit(5)
        em.set("t", t)
        em.set("observation", [round(float(v), 4) for v in o_tuple])
        em.emit(6)
        tau += float(np.linalg.norm(o - prev))
        em.set("tau", round(tau, 4))
        t0 = time.perf_counter()
        L: dict[str, float] = {}
        for g in labels:
            em.emit(7)
            em.set("g", g)
            em.emit(8)
            d = np.array([np.linalg.norm(o - _at(pts, arc, tau)) for pts, arc in M[g]])
            S[g] += d
            em.set_goal(g, "dist", round(float(d.mean()), 4))
            em.set_goal(g, "D", round(float(S[g].mean()) / t, 4))
            em.emit(9)
            with np.errstate(divide="ignore"):
                L[g] = float(np.mean(1.0 - np.exp(-t / S[g])))
            em.set_goal(g, "L", round(L[g], 6))
        total = sum(L.values())
        P = {g: (L[g] / total if total > 0 else 1.0 / len(labels)) for g in labels}
        for g in labels:
            em.emit(10)
            em.set("g", g)
            em.emit(11)
            em.set_goal(g, "P", round(P[g], 6))
        em.planning_time += time.perf_counter() - t0
        em.emit(12)
        ranking = ranking_of(L, order)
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
        "planner_calls": em.calls,
        "planning_time": round(em.planning_time, 4),
        "events": em.seq,
        "pruned": {},
    }
