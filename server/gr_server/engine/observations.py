"""Turning an observed path into a sequence of observations.

An observation is a pose the observed robot was seen at. The start pose is not
an observation (the recognizer knows it in advance, as O(∅) in the 2016 paper).
Every sampler ends with the path's final pose.

Samplers are options of an experiment ("observation_sampling"):
  even:<n>        n points evenly spaced by position along the path (2016 example: 10)
  spacing:<frac>  points every frac × (diagonal of the scene bounds) along the path,
                  like OMPL's path interpolation at its collision-check resolution (0.01)
  waypoints       the path's own states after the start
"""

from __future__ import annotations

import numpy as np


def _arc_lengths(poses: np.ndarray) -> np.ndarray:
    seg = np.linalg.norm(np.diff(poses[:, :3], axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(seg)])


def _slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    dot = float(np.dot(q0, q1))
    if dot < 0:  # take the short way round
        q1, dot = -q1, -dot
    if dot > 0.9995:
        q = q0 + t * (q1 - q0)
        return q / np.linalg.norm(q)
    theta = np.arccos(dot)
    return (np.sin((1 - t) * theta) * q0 + np.sin(t * theta) * q1) / np.sin(theta)


def pose_at(poses: np.ndarray, s: float, arc: np.ndarray | None = None) -> np.ndarray:
    """Pose at arc length s (position linear, rotation slerp within the segment)."""
    arc = _arc_lengths(poses) if arc is None else arc
    s = float(np.clip(s, 0.0, arc[-1]))
    i = int(np.searchsorted(arc, s, side="right") - 1)
    i = min(i, len(poses) - 2)
    span = arc[i + 1] - arc[i]
    t = 0.0 if span == 0 else (s - arc[i]) / span
    pos = poses[i, :3] + t * (poses[i + 1, :3] - poses[i, :3])
    rot = _slerp(poses[i, 3:], poses[i + 1, 3:], t)
    return np.concatenate([pos, rot])


def sample(poses, method: str, bounds_diagonal: float | None = None) -> list[dict]:
    """Observations for a path: [{index, pose, s}], index from 1, s = arc length from the start."""
    poses = np.asarray(poses, dtype=float)
    if len(poses) < 2:
        raise ValueError("A path needs at least two poses")
    arc = _arc_lengths(poses)
    total = arc[-1]

    if method == "waypoints":
        points = [(arc[i], poses[i]) for i in range(1, len(poses))]
    elif method.startswith("even:"):
        n = int(method.split(":", 1)[1])
        if n < 1:
            raise ValueError("even:<n> needs n >= 1")
        points = [(total * k / n, pose_at(poses, total * k / n, arc)) for k in range(1, n + 1)]
    elif method.startswith("spacing:"):
        if not bounds_diagonal:
            raise ValueError("spacing:<frac> needs the scene's bounds diagonal")
        step = float(method.split(":", 1)[1]) * bounds_diagonal
        n = max(1, int(np.ceil(total / step)))
        points = [(total * k / n, pose_at(poses, total * k / n, arc)) for k in range(1, n + 1)]
    else:
        raise ValueError(f"Unknown observation sampling: {method!r}")

    return [{"index": i + 1, "pose": [round(float(v), 4) for v in p], "s": round(float(s), 3)} for i, (s, p) in enumerate(points)]


SAMPLING_OPTIONS = [
    {"id": "even:10", "label": "10 points evenly spaced along the path (2016 worked example)"},
    {"id": "spacing:0.01", "label": "A point every 1% of the scene diagonal (OMPL interpolation)"},
    {"id": "spacing:0.02", "label": "A point every 2% of the scene diagonal (2017: matches the paper's call counts)"},
    {"id": "waypoints", "label": "The planner's waypoints"},
]
