"""Online Goal Mirroring (Vered, Kaminka & Biham, ACS 2016, Algorithm 1), instrumented.

The recognizer runs the paper's pseudocode line by line. Before each line it
emits an event, as a debugger would stop there: the line number, the loop
variables, and everything that changed since the previous event (that is, the
effects of the line just executed). Folding the events from the start gives
the full state at any point, so a recorded run can be stepped forwards and
backwards.

t = 0 is the paper's first loop iteration: no observation yet, O_t(0) is the
start pose O(∅) and Δ = 0. The measures use t = 1..N only.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .base import Context, Emitter, finite, line_dicts, plan_record, ranking_of

SCORE_LINES = {
    "ratio": "score(g) ← cost(m̄_g) / (Δ + cost(m′_g))",
    "difference": "score(g) ← 1 / ( |cost(m̄_g) − (Δ + cost(m′_g))| + ε )",
}

TITLE = "Online goal mirroring (Vered, Kaminka & Biham 2016, Algorithm 1)"
OPTIONS = {
    "scoring": [
        {"id": "ratio", "label": "Ratio of costs (2016)"},
        {"id": "difference", "label": "Difference of costs (Ramírez & Geffner 2010)"},
    ],
}
PRESETS: list[dict] = []
VIEW = {
    "scalars": [
        {"key": "t", "label": "t", "kind": "int", "of": "T"},
        {"key": "g", "label": "g", "kind": "goal"},
        {"key": "delta", "label": "Δ", "kind": "num"},
        {"key": "observation", "label": "O_t(t)", "kind": "pose", "t0_note": "start, O(∅)"},
    ],
    "columns": [
        {"key": "ideal_cost", "label": "cost(m̄_g)", "title": "Cost of the ideal plan from the start", "kind": "num", "static": True},
        {"key": "suffix_cost", "label": "cost(m′_g)", "title": "Cost of the plan from the current observation", "kind": "num"},
        {"key": "score", "label": "score", "kind": "num", "digits": 3},
        {"key": "P", "label": "P", "kind": "p"},
        {"key": "rank", "label": "rank", "kind": "int"},
    ],
}


def run_tag(cfg: dict) -> str:
    return cfg["scoring"]


def pseudocode(cfg: dict) -> list[dict]:
    scoring = cfg["scoring"]
    if scoring not in SCORE_LINES:
        raise ValueError(f"Unknown scoring {scoring!r}; known: {sorted(SCORE_LINES)}")
    lines = [
        (1, 0, "for all g ∈ G do"),
        (2, 1, "m̄_g ← planner(W, g, O(∅))"),
        (3, 0, "for t = 0 to T do"),
        (4, 1, "Δ ← cost(O_t)"),
        (5, 1, "for all g ∈ G do"),
        (6, 2, "m′_g ← planner(W, g, O_t(t))"),
        (7, 2, SCORE_LINES[scoring]),
        (8, 1, "P(G|O(t)) ← η · score(g)"),
    ]
    return line_dicts(lines, goal_loop={1, 2, 5, 6, 7})


def run(ctx: Context, sink: Callable[[dict], None]) -> dict:
    """Run the recognizer, sending events to `sink`. Returns the result summary."""
    G = list(ctx.goals)
    order = {g: i for i, g in enumerate(ctx.tie_break or G)}
    scoring = ctx.params.get("scoring", "ratio")
    epsilon = float(ctx.params.get("difference_epsilon", 1.0))
    em = Emitter(sink)
    em.emit(None, phase="start", G=G, T=len(ctx.observations), true_goal=ctx.true_goal)

    def call_planner(a, b):
        return em.call_planner(ctx, a, b)

    # Lines 1-2: ideal plans from the start, once per goal.
    ideal_cost: dict[str, float] = {}
    for g in G:
        em.emit(1)
        em.set("g", g)  # the for line binds g; visible from the next stop on
        em.emit(2)
        out = call_planner(ctx.start, ctx.goals[g])
        ideal_cost[g] = out.cost
        em.set_goal(g, "ideal_cost", finite(out.cost))
        em.plan(plan_record("ideal", g, None, out.cost, out.poses, out.solved, out.time))

    O = [ctx.start, *ctx.observations]  # O[0] = O(∅)
    prefix = np.array([p[:3] for p in O], dtype=float)
    ranks_true: list[int] = []
    rankings: list[list[str]] = []  # full ranking after each observation t = 1..N

    # Lines 3-8: one iteration per observation (t = 0 is before the first one).
    for t in range(len(O)):
        em.emit(3)
        em.set("t", t)
        em.set("observation", [round(float(v), 4) for v in O[t]])
        em.emit(4)
        delta = ctx.path_cost(prefix[: t + 1]) if t > 0 else 0.0
        em.set("delta", finite(delta))

        score: dict[str, float] = {}
        for g in G:
            em.emit(5)
            em.set("g", g)
            em.emit(6)
            out = call_planner(O[t], ctx.goals[g])
            em.set_goal(g, "suffix_cost", finite(out.cost))
            em.plan(plan_record("suffix", g, t, out.cost, out.poses, out.solved, out.time))
            em.emit(7)
            forced = delta + out.cost
            if not math.isfinite(forced) or not math.isfinite(ideal_cost[g]):
                s = 0.0
            elif scoring == "ratio":
                s = ideal_cost[g] / forced
            else:
                s = 1.0 / (abs(ideal_cost[g] - forced) + epsilon)
            score[g] = s
            em.set_goal(g, "score", round(s, 6))

        em.emit(8)
        total = sum(score.values())
        P = {g: (score[g] / total if total > 0 else 1.0 / len(G)) for g in G}
        ranking = ranking_of(P, order)
        for g in G:
            em.set_goal(g, "P", round(P[g], 6))
            em.set_goal(g, "rank", ranking.index(g) + 1)
        em.set("ranking", ranking)
        if t > 0:
            ranks_true.append(ranking.index(ctx.true_goal) + 1)
            rankings.append(ranking)
        em.set("true_rank", ranking.index(ctx.true_goal) + 1)

    em.emit(None, phase="done")
    return {
        "ranks_true": ranks_true,
        "rankings": rankings,
        "planner_calls": em.calls,
        "planning_time": round(em.planning_time, 4),
        "events": em.seq,
    }
