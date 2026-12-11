"""Rigid-body motion planning in a scene with OMPL (SE(3), as OMPL.app does).

`plan()` is one planner call: start pose to goal pose under a time limit. It
returns the path as poses and its length. Which planner, the time limit, and
whether the path is simplified are options of the experiment.

Note on reproducibility: OMPL's random seed is process-wide and can only be set
before OMPL creates its first random generator (`seed_process`). Even then a
*time-limited* planner explores a different number of samples on a faster or
busier machine, so runs are reproducible only by recording them.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from ompl import base as ob
from ompl import geometric as og
from ompl import util as ou

from .scene import Pose, Scene

ou.setLogLevel(ou.LOG_WARN)

PLANNERS = {
    "TRRT": og.TRRT,
    "RRTstar": og.RRTstar,
    "RRT": og.RRT,
    "RRTConnect": og.RRTConnect,
}

_seeded: int | None = None


def seed_process(seed: int) -> None:
    """Set OMPL's process-wide seed. Must run before the first planner call in this process."""
    global _seeded
    if _seeded is not None and _seeded != seed:
        raise RuntimeError(f"OMPL already seeded with {_seeded} in this process")
    ou.RNG.setSeed(seed)
    _seeded = seed


@dataclass
class PlannerOptions:
    planner: str = "TRRT"
    time_limit: float = 1.0
    simplify: bool = True
    # Fraction of the state space's extent between collision checks along a motion
    # (OMPL's default is 0.01, which is also what OMPL.app uses).
    check_resolution: float = 0.01


@dataclass
class PlanResult:
    solved: bool
    exact: bool
    poses: np.ndarray  # (N, 7): x, y, z, qx, qy, qz, qw
    length: float  # OMPL path length (SE(3) distance: translation + weighted rotation)
    position_length: float  # length of the position polyline only
    planning_time: float  # seconds spent in solve()
    simplify_time: float  # seconds spent simplifying (0 if not simplified)
    collision_checks: int
    status: str = ""
    planner: str = ""
    extra: dict = field(default_factory=dict)


def _set_pose(state, pose: Pose) -> None:
    x, y, z, qx, qy, qz, qw = pose
    state.setXYZ(x, y, z)
    # OMPL rejects quaternions whose norm is off by more than ~1e-9, which any rounded
    # or JSON-stored pose is: normalize here, at the boundary.
    n = (qx * qx + qy * qy + qz * qz + qw * qw) ** 0.5 or 1.0
    rot = state.rotation()
    rot.x, rot.y, rot.z, rot.w = qx / n, qy / n, qz / n, qw / n


def _get_pose(state) -> tuple:
    rot = state.rotation()
    return (state.getX(), state.getY(), state.getZ(), rot.x, rot.y, rot.z, rot.w)


def position_length(poses: np.ndarray) -> float:
    if len(poses) < 2:
        return 0.0
    return float(np.linalg.norm(np.diff(poses[:, :3], axis=0), axis=1).sum())


def plan(scene: Scene, start: Pose, goal: Pose, options: PlannerOptions | None = None) -> PlanResult:
    opts = options or PlannerOptions()
    if opts.planner not in PLANNERS:
        raise ValueError(f"Unknown planner {opts.planner!r}; known: {sorted(PLANNERS)}")

    space = ob.SE3StateSpace()
    bounds = ob.RealVectorBounds(3)
    for i in range(3):
        bounds.setLow(i, float(scene.bounds_min[i]))
        bounds.setHigh(i, float(scene.bounds_max[i]))
    space.setBounds(bounds)

    ss = og.SimpleSetup(space)
    si = ss.getSpaceInformation()

    def is_valid(state) -> bool:
        return scene.is_valid(_get_pose(state))

    ss.setStateValidityChecker(ob.StateValidityCheckerFn(is_valid))
    si.setStateValidityCheckingResolution(opts.check_resolution)

    s, g = ob.State(space), ob.State(space)
    _set_pose(s(), start)
    _set_pose(g(), goal)
    ss.setStartAndGoalStates(s, g)
    ss.getProblemDefinition().setOptimizationObjective(ob.PathLengthOptimizationObjective(si))
    ss.setPlanner(PLANNERS[opts.planner](si))

    checks_before = scene.checks
    t0 = time.perf_counter()
    status = ss.solve(opts.time_limit)
    planning_time = time.perf_counter() - t0

    solved = bool(status)
    exact = ss.haveExactSolutionPath()
    simplify_time = 0.0
    if solved and opts.simplify:
        t1 = time.perf_counter()
        ss.simplifySolution()
        simplify_time = time.perf_counter() - t1

    if solved:
        path = ss.getSolutionPath()
        poses = np.array([_get_pose(path.getState(i)) for i in range(path.getStateCount())])
        length = float(path.length())
    else:
        poses = np.empty((0, 7))
        length = float("inf")

    return PlanResult(
        solved=solved,
        exact=exact,
        poses=poses,
        length=length,
        position_length=position_length(poses) if solved else float("inf"),
        planning_time=planning_time,
        simplify_time=simplify_time,
        collision_checks=scene.checks - checks_before,
        status=str(status),
        planner=opts.planner,
    )
