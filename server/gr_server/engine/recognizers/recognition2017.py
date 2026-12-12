"""Heuristic online goal recognition (Vered & Kaminka, IJCAI 2017, Algorithm 1), instrumented.

The 2016 recognizer generalized with two decision points:
  RECOMPUTE(m_υ, o)  call the planner for new suffixes only when the new observation
                     may change the top-ranked goal υ; otherwise trim the old suffixes;
  PRUNE(m⁺_g, o, g)  drop goal g for good when o leads away from it.

Options (see OPTIONS): recompute = always | closest_plan | never, prune = never | angle,
and the score (ratio as in the paper, or the difference of costs). The paper's five
variants are PRESETS. With recompute = always and prune = never it makes the same
planner calls as the 2016 algorithm (the paper's Theorem 1), |G|(1 + |O|).

Choices the paper leaves open, made here:
  - The prefix m⁻_g starts at the initial pose I (the paper writes ∅), so that
    cost(m_g) and cost(i_g) both measure a trajectory from I to g.
  - RECOMPUTE(closest_plan) is true while there is no υ yet (the first observation),
    and compares dist(o, m_g) over the whole m_g = m⁻_g ⊕ m⁺_g; a tie keeps υ.
  - PRUNE(angle) measures α_g at the end of m⁻_g (the previous observation, or I)
    between the new observation o and the first move of the old suffix m⁺_g. It never
    prunes the last goal, and does not prune a goal that has no plan.
  - Trimming (line 15): o_e is the point of m⁺_g closest to o; the new suffix is
    o → o_e → the rest of the old suffix. The segment o → o_e is not collision-checked.
  - A goal whose plan failed has an infinite cost and scores 0. Pruned goals have
    P = 0 and rank after all remaining goals.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .base import Context, Emitter, finite, line_dicts, plan_record, ranking_of

TITLE = "Heuristic online goal recognition (Vered & Kaminka 2017, Algorithm 1)"

OPTIONS = {
    "recompute": [
        {"id": "always", "label": "Always (baseline)"},
        {"id": "closest_plan", "label": "When o is nearer another goal's plan than m_υ"},
        {"id": "never", "label": "Never (plan once per goal)"},
    ],
    "prune": [
        {"id": "never", "label": "Never"},
        {"id": "angle", "label": "When o turns away from the plan (angle)"},
    ],
    "scoring": [
        {"id": "ratio", "label": "Ratio of costs (2016, 2017)"},
        {"id": "difference", "label": "Difference of costs (Ramírez & Geffner 2010)"},
    ],
}

PRESETS = [
    {"id": "baseline", "label": "Baseline", "options": {"recompute": "always", "prune": "never", "scoring": "ratio"}},
    {"id": "no_recompute", "label": "No Recompute", "options": {"recompute": "never", "prune": "never", "scoring": "ratio"}},
    {"id": "recompute", "label": "Recompute", "options": {"recompute": "closest_plan", "prune": "never", "scoring": "ratio"}},
    {"id": "prune", "label": "Prune", "options": {"recompute": "always", "prune": "angle", "scoring": "ratio"}},
    {"id": "both", "label": "Both", "options": {"recompute": "closest_plan", "prune": "angle", "scoring": "ratio"}},
]

VIEW = {
    "scalars": [
        {"key": "t", "label": "t", "kind": "int", "of": "T", "title": "Observations seen so far"},
        {"key": "observation", "label": "o", "kind": "pose"},
        {"key": "upsilon", "label": "υ", "kind": "goal", "title": "The top-ranked goal"},
        {"key": "recompute", "label": "RECOMPUTE", "kind": "bool"},
        {"key": "G", "label": "|G|", "kind": "count", "title": "Goals not pruned"},
        {"key": "prefix_cost", "label": "cost(m⁻)", "kind": "num", "title": "Cost of the observed prefix, I to o"},
        {"key": "g", "label": "g", "kind": "goal"},
    ],
    "columns": [
        {"key": "ideal_cost", "label": "cost(i_g)", "title": "Cost of the ideal plan from I", "kind": "num", "static": True},
        {"key": "dist", "label": "dist(o, m_g)", "title": "Distance from o to the plan m_g (RECOMPUTE)", "kind": "num",
         "when": {"recompute": "closest_plan"}},
        {"key": "angle", "label": "α_g", "title": "Angle between o and the plan's heading (PRUNE)", "kind": "angle",
         "when": {"prune": "angle"}},
        {"key": "suffix_cost", "label": "cost(m⁺_g)", "title": "Cost of the plan suffix from the last observation", "kind": "num"},
        {"key": "score", "label": "score", "kind": "num", "digits": 3},
        {"key": "P", "label": "P", "kind": "p"},
        {"key": "rank", "label": "rank", "kind": "int"},
    ],
}

GOAL_LOOP = {3, 4, 5, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 25}


def _check(cfg: dict) -> None:
    for key, opts in OPTIONS.items():
        if cfg.get(key) not in {o["id"] for o in opts}:
            raise ValueError(f"Unknown {key} {cfg.get(key)!r}; known: {[o['id'] for o in opts]}")


def run_tag(cfg: dict) -> str:
    for p in PRESETS:
        if all(cfg.get(k) == v for k, v in p["options"].items()):
            return p["id"]
    return f"{cfg['recompute']}_{cfg['prune']}_{cfg['scoring']}"


def pseudocode(cfg: dict) -> list[dict]:
    _check(cfg)
    angle = float(cfg.get("prune_angle", 120))
    recompute = {
        "always": "return true",
        "never": "return false",
        "closest_plan": "return υ = ∅ ∨ dist(o, m_υ) > min_g∈G dist(o, m_g)",
    }[cfg["recompute"]]
    prune = {"never": "return false", "angle": f"return α_g > {angle:g}° ∧ |G| > 1"}[cfg["prune"]]
    score = {
        "ratio": "return cost(i_g) / cost(m_g)",
        "difference": "return 1 / ( |cost(i_g) − cost(m_g)| + ε )",
    }[cfg["scoring"]]
    lines = [
        (1, 0, "∀g : m_g ← ∅, m⁻_g ← ⟨I⟩"),
        (2, 0, "υ ← ∅"),
        (3, 0, "for all g ∈ G do"),
        (4, 1, "i_g ← planner(I, g)"),
        (5, 1, "m⁺_g ← i_g"),
        (6, 0, "while new o ∈ O available do"),
        (7, 1, "if RECOMPUTE(m_υ, o) then"),
        (8, 2, "for all g ∈ G do"),
        (9, 3, "if PRUNE(m⁺_g, o, g) then"),
        (10, 4, "G ← G − {g}"),
        (11, 3, "else"),
        (12, 4, "m⁺_g ← planner(o, g)"),
        (13, 1, "else"),
        (14, 2, "for all g ∈ G do"),
        (15, 3, "m⁺_g ← m⁺_g ⊖ prefix(o, m⁺_g)"),
        (16, 1, "for all g ∈ G do"),
        (17, 2, "m⁻_g ← m⁻_g ⊕ o"),
        (18, 2, "m_g ← m⁻_g ⊕ m⁺_g"),
        (19, 1, "for all g ∈ G do"),
        (20, 2, "P(g|O) ← η · score(g)"),
        (21, 1, "υ ← argmax_g∈G P(g|O)"),
        (22, 0, "function RECOMPUTE(m_υ, o)"),
        (23, 1, recompute),
        (24, 0, "function PRUNE(m⁺_g, o, g)"),
        (25, 1, prune),
        (26, 0, "function score(g)"),
        (27, 1, score),
    ]
    return line_dicts(lines, GOAL_LOOP)


# ---- geometry ----

def _closest_on_polyline(pts: np.ndarray, p: np.ndarray) -> tuple[float, int, float]:
    """(distance, segment index i, fraction u along pts[i] → pts[i+1]) of the point of a polyline closest to p."""
    if len(pts) == 1:
        return float(np.linalg.norm(p - pts[0])), 0, 0.0
    a, b = pts[:-1], pts[1:]
    ab = b - a
    denom = np.einsum("ij,ij->i", ab, ab)
    u = np.where(denom > 0, np.einsum("ij,ij->i", p - a, ab) / np.where(denom > 0, denom, 1.0), 0.0).clip(0.0, 1.0)
    d = np.linalg.norm(a + u[:, None] * ab - p, axis=1)
    i = int(np.argmin(d))
    return float(d[i]), i, float(u[i])


def _trim(suffix: np.ndarray, o: np.ndarray) -> np.ndarray:
    """m⁺ ⊖ prefix(o, m⁺): start at o, join the old suffix at o_e (its point closest to o), keep the rest."""
    if len(suffix) == 0:
        return suffix
    _, i, u = _closest_on_polyline(suffix[:, :3], o[:3])
    if len(suffix) == 1:
        return np.vstack([o, suffix])
    o_e = suffix[i].copy()
    o_e[:3] = suffix[i, :3] + u * (suffix[i + 1, :3] - suffix[i, :3])
    rest = suffix[i + 1:]
    parts = [o[None, :]]
    if np.linalg.norm(o_e[:3] - o[:3]) > 1e-9 and np.linalg.norm(o_e[:3] - rest[0, :3]) > 1e-9:
        parts.append(o_e[None, :])
    parts.append(rest)
    return np.vstack(parts)


def _angle(prev: np.ndarray, o: np.ndarray, suffix: np.ndarray) -> float | None:
    """α_g: the angle at prev between o and the first move of the suffix (which starts at prev)."""
    u = o[:3] - prev[:3]
    if len(suffix) == 0 or np.linalg.norm(u) < 1e-9:
        return None
    for q in suffix[:, :3]:
        v = q - prev[:3]
        if np.linalg.norm(v) > 1e-6:
            c = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))
            return math.degrees(math.acos(max(-1.0, min(1.0, c))))
    return None


# ---- the algorithm ----

def run(ctx: Context, sink: Callable[[dict], None]) -> dict:
    """Run the recognizer, sending events to `sink`. Returns the result summary."""
    cfg = {"recompute": "always", "prune": "never", "scoring": "ratio", **ctx.params}
    _check(cfg)
    limit = float(cfg.get("prune_angle", 120))
    epsilon = float(cfg.get("difference_epsilon", 1.0))
    labels = list(ctx.goals)
    order = {g: i for i, g in enumerate(ctx.tie_break or labels)}
    em = Emitter(sink)
    em.emit(None, phase="start", G=list(labels), goal_labels=labels, T=len(ctx.observations), true_goal=ctx.true_goal)

    I = np.asarray(ctx.start, dtype=float)
    prefix = [I]  # m⁻ (the same for every goal still in G)
    em.emit(1)
    em.set("prefix_cost", 0.0)
    em.emit(2)
    em.set("upsilon", None)
    upsilon: str | None = None

    # Lines 3-5: ideal plans, which are also the first suffixes.
    ideal_cost: dict[str, float] = {}
    suffix: dict[str, np.ndarray] = {}
    suffix_cost: dict[str, float] = {}
    for g in labels:
        em.emit(3)
        em.set("g", g)
        em.emit(4)
        out = em.call_planner(ctx, ctx.start, ctx.goals[g])
        ideal_cost[g] = out.cost
        em.set_goal(g, "ideal_cost", finite(out.cost))
        em.plan(plan_record("ideal", g, None, out.cost, out.poses, out.solved, out.time))
        em.emit(5)
        suffix[g] = np.asarray(out.poses, dtype=float).reshape(-1, 7)
        suffix_cost[g] = out.cost
        em.set_goal(g, "suffix_cost", finite(out.cost))
        em.plan(plan_record("suffix", g, 0, out.cost, suffix[g], out.solved, source="ideal"))

    G = list(labels)
    pruned_at: dict[str, int] = {}
    plan_m: dict[str, np.ndarray] = {}  # m_g positions, from the previous observation
    ranks_true: list[int] = []
    rankings: list[list[str]] = []

    def cost_of(poses: np.ndarray) -> float:
        return ctx.path_cost(poses[:, :3]) if len(poses) else math.inf

    for t, o_tuple in enumerate(ctx.observations, start=1):
        o = np.asarray(o_tuple, dtype=float)
        em.emit(6)
        em.set("t", t)
        em.set("observation", [round(float(v), 4) for v in o])
        em.emit(7)

        # RECOMPUTE(m_υ, o)
        em.emit(23)
        if cfg["recompute"] == "always":
            recompute = True
        elif cfg["recompute"] == "never":
            recompute = False
        elif upsilon is None:
            recompute = True
        else:
            dist = {g: _closest_on_polyline(plan_m[g], o[:3])[0] for g in G}
            for g in G:
                em.set_goal(g, "dist", round(dist[g], 3))
            recompute = dist[upsilon] > min(dist.values()) + 1e-9
        em.set("recompute", recompute)

        prev = prefix[-1]
        if recompute:
            for g in list(G):
                em.emit(8)
                em.set("g", g)
                em.emit(9)
                # PRUNE(m⁺_g, o, g)
                em.emit(25)
                prune = False
                if cfg["prune"] == "angle":
                    alpha = _angle(prev, o, suffix[g])
                    em.set_goal(g, "angle", None if alpha is None else round(alpha, 2))
                    prune = alpha is not None and alpha > limit and len(G) > 1
                em.set("pruned", prune)
                if prune:
                    em.emit(10)
                    G.remove(g)
                    em.set("G", list(G))
                    pruned_at[g] = t
                    em.set_goal(g, "pruned", t)
                    em.set_goal(g, "P", 0.0)
                else:
                    em.emit(12)
                    out = em.call_planner(ctx, tuple(o), ctx.goals[g])
                    suffix[g] = np.asarray(out.poses, dtype=float).reshape(-1, 7)
                    suffix_cost[g] = out.cost
                    em.set_goal(g, "suffix_cost", finite(out.cost))
                    em.plan(plan_record("suffix", g, t, out.cost, suffix[g], out.solved, out.time, source="planner"))
        else:
            for g in G:
                em.emit(14)
                em.set("g", g)
                em.emit(15)
                suffix[g] = _trim(suffix[g], o)
                suffix_cost[g] = cost_of(suffix[g]) if math.isfinite(suffix_cost[g]) else math.inf
                em.set_goal(g, "suffix_cost", finite(suffix_cost[g]))
                em.plan(plan_record("suffix", g, t, suffix_cost[g], suffix[g], math.isfinite(suffix_cost[g]), source="trimmed"))

        prefix.append(o)
        prefix_pts = np.array([p[:3] for p in prefix])
        prefix_cost = ctx.path_cost(prefix_pts)
        plan_cost: dict[str, float] = {}
        for g in G:
            em.emit(16)
            em.set("g", g)
            em.emit(17)
            em.set("prefix_cost", round(prefix_cost, 4))
            em.emit(18)
            plan_m[g] = np.vstack([prefix_pts, suffix[g][:, :3]]) if len(suffix[g]) else prefix_pts
            plan_cost[g] = prefix_cost + suffix_cost[g]
            em.set_goal(g, "plan_cost", finite(plan_cost[g]))

        score: dict[str, float] = {}
        for g in G:
            if not math.isfinite(plan_cost[g]) or not math.isfinite(ideal_cost[g]):
                score[g] = 0.0
            elif cfg["scoring"] == "ratio":
                score[g] = ideal_cost[g] / plan_cost[g]
            else:
                score[g] = 1.0 / (abs(ideal_cost[g] - plan_cost[g]) + epsilon)
        total = sum(score.values())
        P = {g: (score[g] / total if total > 0 else 1.0 / len(G)) for g in G}
        for g in G:
            em.emit(19)
            em.set("g", g)
            em.emit(20)
            em.set_goal(g, "score", round(score[g], 6))
            em.set_goal(g, "P", round(P[g], 6))

        em.emit(21)
        pruned = set(labels) - set(G)
        ranking = ranking_of({g: P.get(g, 0.0) for g in labels}, order, last=pruned)
        upsilon = ranking[0]
        for g in labels:
            em.set_goal(g, "rank", ranking.index(g) + 1)
        em.set("upsilon", upsilon)
        em.set("ranking", ranking)
        em.set("true_rank", ranking.index(ctx.true_goal) + 1)
        ranks_true.append(ranking.index(ctx.true_goal) + 1)
        rankings.append(ranking)

    em.emit(None, phase="done")
    return {
        "ranks_true": ranks_true,
        "rankings": rankings,
        "planner_calls": em.calls,
        "planning_time": round(em.planning_time, 4),
        "events": em.seq,
        "pruned": pruned_at,
    }
