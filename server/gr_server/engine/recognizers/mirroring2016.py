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
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

SCORE_LINES = {
    "ratio": "score(g) ← cost(m̄_g) / (Δ + cost(m′_g))",
    "difference": "score(g) ← 1 / ( |cost(m̄_g) − (Δ + cost(m′_g))| + ε )",
}


TITLE = "Online goal mirroring (Vered, Kaminka & Biham 2016, Algorithm 1)"
OPTIONS = {"scoring": list(SCORE_LINES)}


def pseudocode(scoring: str) -> list[dict]:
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
    return [{"line": n, "indent": i, "text": text} for n, i, text in lines]


@dataclass
class PlanOutcome:
    poses: np.ndarray
    cost: float  # math.inf if the planner did not reach the goal exactly
    solved: bool
    time: float


@dataclass
class Context:
    """Everything the recognizer needs; built by the runner from an experiment's configuration."""

    goals: dict[str, tuple]  # label -> goal pose
    start: tuple  # O(∅)
    observations: list[tuple]  # O_t(t) for t = 1..N
    true_goal: str
    scoring: str
    epsilon: float
    plan: Callable[[tuple, tuple], PlanOutcome]
    path_cost: Callable[[np.ndarray], float]
    tie_break: list[str] = field(default_factory=list)  # goal order for equal P


class Emitter:
    """Collects changes caused by the executing line and attaches them to the next event."""

    def __init__(self, sink: Callable[[dict], None]):
        self.sink = sink
        self.seq = 0
        self.changes: dict = {}
        self.plans: list[dict] = []
        self.calls = 0
        self.planning_time = 0.0
        self.t0 = time.perf_counter()

    def set(self, key: str, value) -> None:
        self.changes[key] = value

    def set_goal(self, g: str, key: str, value) -> None:
        self.changes.setdefault("goals", {}).setdefault(g, {})[key] = value

    def plan(self, record: dict) -> None:
        self.plans.append(record)

    def emit(self, line: int | None, phase: str = "line", **bindings) -> None:
        self.changes.update(bindings)
        event = {
            "seq": self.seq,
            "phase": phase,
            "line": line,
            "changes": self.changes,
            "planner_calls": self.calls,
            "planning_time": round(self.planning_time, 4),
            "elapsed": round(time.perf_counter() - self.t0, 4),
        }
        if self.plans:
            event["plans"] = self.plans
        self.sink(event)
        self.seq += 1
        self.changes = {}
        self.plans = []


def _finite(x: float) -> float | None:
    return None if x is None or not math.isfinite(x) else round(float(x), 4)


def run(ctx: Context, sink: Callable[[dict], None]) -> dict:
    """Run the recognizer, sending events to `sink`. Returns the result summary."""
    G = list(ctx.goals)
    order = {g: i for i, g in enumerate(ctx.tie_break or G)}
    em = Emitter(sink)
    em.emit(None, phase="start", G=G, T=len(ctx.observations), true_goal=ctx.true_goal)

    def call_planner(a, b) -> PlanOutcome:
        out = ctx.plan(a, b)
        em.calls += 1
        em.planning_time += out.time
        return out

    # Lines 1-2: ideal plans from the start, once per goal.
    ideal_cost: dict[str, float] = {}
    for g in G:
        em.emit(1)
        em.set("g", g)  # the for line binds g; visible from the next stop on
        em.emit(2)
        out = call_planner(ctx.start, ctx.goals[g])
        ideal_cost[g] = out.cost
        em.set_goal(g, "ideal_cost", _finite(out.cost))
        em.plan({"kind": "ideal", "goal": g, "t": None, "cost": _finite(out.cost), "solved": out.solved,
                 "time": round(out.time, 4), "poses": out.poses.round(3).tolist()})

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
        em.set("delta", _finite(delta))

        score: dict[str, float] = {}
        for g in G:
            em.emit(5)
            em.set("g", g)
            em.emit(6)
            out = call_planner(O[t], ctx.goals[g])
            em.set_goal(g, "suffix_cost", _finite(out.cost))
            em.plan({"kind": "suffix", "goal": g, "t": t, "cost": _finite(out.cost), "solved": out.solved,
                     "time": round(out.time, 4), "poses": out.poses.round(3).tolist()})
            em.emit(7)
            forced = delta + out.cost
            if not math.isfinite(forced) or not math.isfinite(ideal_cost[g]):
                s = 0.0
            elif ctx.scoring == "ratio":
                s = ideal_cost[g] / forced
            else:
                s = 1.0 / (abs(ideal_cost[g] - forced) + ctx.epsilon)
            score[g] = s
            em.set_goal(g, "score", round(s, 6))

        em.emit(8)
        total = sum(score.values())
        P = {g: (score[g] / total if total > 0 else 1.0 / len(G)) for g in G}
        ranking = sorted(G, key=lambda g: (-P[g], order[g]))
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
