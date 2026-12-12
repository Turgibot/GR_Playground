"""What every recognizer shares: the run context, planner outcomes, and the event emitter.

A recognizer module provides:
  TITLE                 its name and source
  OPTIONS               {option: [{id, label}]}: the settings a run can choose from dropdowns
  PRESETS               [{id, label, options}]: named combinations (e.g. a paper's variants), may be empty
  VIEW                  how the debugger shows its variables: {scalars: [...], columns: [...]}
  pseudocode(cfg)       the lines the debugger shows, for a resolved configuration;
                        each {line, indent, text, goal_loop}: goal_loop marks lines run per goal g
  run_tag(cfg)          a short [a-z_]+ name of the configuration, for run ids and labels
  run(ctx, sink)        the instrumented algorithm: emits one event before every line it runs

Events: before each line the recognizer emits {seq, phase, line, changes, ...},
where `changes` holds what the previous line changed. Folding the events from
the start gives the full state at any point, so a recorded run can be stepped
forwards and backwards.
"""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np


@dataclass
class PlanOutcome:
    poses: np.ndarray
    cost: float  # math.inf if the planner did not reach the goal exactly
    solved: bool
    time: float


@dataclass
class Context:
    """Everything a recognizer needs; built by the runner from an experiment's configuration."""

    goals: dict[str, tuple]  # label -> goal pose
    start: tuple  # the observed agent's initial pose (known in advance)
    observations: list[tuple]  # o_1 .. o_N
    true_goal: str
    plan: Callable[[tuple, tuple], PlanOutcome]
    path_cost: Callable[[np.ndarray], float]  # cost of a trajectory given as an (n, 3+) array
    params: dict = field(default_factory=dict)  # the resolved configuration (scoring, heuristics, ...)
    tie_break: list[str] = field(default_factory=list)  # goal order for equal P
    scene: object | None = None  # the loaded Scene, for recognizers that work on its geometry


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

    def call_planner(self, ctx: Context, a, b) -> PlanOutcome:
        out = ctx.plan(a, b)
        self.calls += 1
        self.planning_time += out.time
        return out


def finite(x: float | None) -> float | None:
    """JSON-safe number: None stands for infinity (no plan)."""
    return None if x is None or not math.isfinite(x) else round(float(x), 4)


def plan_record(kind: str, goal: str, t: int | None, cost: float, poses: np.ndarray, solved: bool = True,
                time_s: float = 0.0, source: str | None = None) -> dict:
    rec = {"kind": kind, "goal": goal, "t": t, "cost": finite(cost), "solved": solved, "time": round(time_s, 4),
           "poses": np.asarray(poses).round(3).tolist()}
    if source:
        rec["source"] = source
    return rec


def ranking_of(P: dict[str, float], order: dict[str, int], last: set[str] = frozenset()) -> list[str]:
    """Goals by decreasing P, ties in goal order; goals in `last` (e.g. pruned) after all others."""
    return sorted(P, key=lambda g: (g in last, -P[g], order[g]))


def line_dicts(lines: list[tuple], goal_loop: set[int]) -> list[dict]:
    return [{"line": n, "indent": i, "text": text, "goal_loop": n in goal_loop} for n, i, text in lines]


def option_combinations(options: dict[str, list[dict]]) -> list[dict]:
    keys = list(options)
    return [dict(zip(keys, combo)) for combo in itertools.product(*([o["id"] for o in options[k]] for k in keys))]
