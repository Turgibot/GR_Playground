"""Geodesic distance fields: the cost of reaching a goal from anywhere, without a planner.

The scene's free space is voxelized once: a voxel is free when its centre is at
least `clearance` from every environment triangle, and only the free component
the problem's points live in is kept. For a goal g, fast marching (scikit-fmm)
then gives d_g(x), the length of the shortest path from x to g through that
free space, for every voxel at once. Reading d_g at a point is a trilinear
interpolation, so after a field is built a cost is a lookup, not a planner call.

Choices made here:
  - Clearance stands in for the rigid robot: the reference point keeps this far
    from the walls. The default, 12, is just under the robot's smallest
    half-width (about 14.5), so the robot fits in some orientation; values from
    8 to 16 give the same recognition results on the cubicles problems.
  - A point outside the free space (closer than `clearance` to a wall, which an
    observed robot can be when it turns) takes the value of the nearest free
    voxel plus the distance to it.
  - Near the goal (within 3 voxels) the value is the straight-line distance, and
    elsewhere never less than it: interpolating the field right at its source
    is a few units off, which matters when two goals are close.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

# 26-neighbourhood offsets, for walking down a field
_OFFSETS = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)])


def _occupancy(triangles: np.ndarray, lo: np.ndarray, shape: np.ndarray, h: float) -> np.ndarray:
    """Voxels touched by any triangle (sampled at a third of a voxel)."""
    occ = np.zeros(tuple(shape), bool)
    for a, b, c in triangles:
        n1 = max(2, int(np.linalg.norm(b - a) / (h / 3)) + 1)
        n2 = max(2, int(np.linalg.norm(c - a) / (h / 3)) + 1)
        u, v = np.meshgrid(np.linspace(0, 1, n1), np.linspace(0, 1, n2), indexing="ij")
        m = (u + v) <= 1
        pts = a + u[m, None] * (b - a) + v[m, None] * (c - a)
        idx = np.clip(np.round((pts - lo) / h).astype(int), 0, shape - 1)
        occ[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    return occ


@dataclass
class FreeSpace:
    lo: np.ndarray
    h: float
    clearance: float
    free: np.ndarray  # bool voxels of the kept component
    near: np.ndarray  # (3, *shape): index of the nearest free voxel
    build_time: float

    @classmethod
    def build(cls, scene, h: float, clearance: float, anchors: list) -> "FreeSpace":
        from scipy import ndimage

        t0 = time.perf_counter()
        lo = np.asarray(scene.bounds_min, float)
        shape = np.ceil((np.asarray(scene.bounds_max) - lo) / h).astype(int) + 1
        occ = _occupancy(np.asarray(scene.env_triangles, float), lo, shape, h)
        free = ndimage.distance_transform_edt(~occ) * h >= clearance
        labels, _ = ndimage.label(free, structure=np.ones((3, 3, 3)))
        # keep the component that holds most anchors (start and goals), each taken at its nearest free voxel
        _, near_any = ndimage.distance_transform_edt(~free, return_indices=True)
        votes = []
        for p in anchors:
            i = np.clip(np.round((np.asarray(p[:3], float) - lo) / h).astype(int), 0, shape - 1)
            votes.append(labels[tuple(near_any[:, i[0], i[1], i[2]])])
        keep = max(set(votes), key=votes.count)
        free = labels == keep
        _, near = ndimage.distance_transform_edt(~free, return_indices=True)
        return cls(lo, h, clearance, free, near.astype(np.int32), time.perf_counter() - t0)

    def index(self, pts) -> np.ndarray:
        return (np.atleast_2d(np.asarray(pts, float))[:, :3] - self.lo) / self.h


@dataclass
class GoalField:
    space: FreeSpace
    goal: np.ndarray
    d: np.ndarray  # float32 distance to the goal for every voxel
    build_time: float
    _cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def build(cls, space: FreeSpace, goal) -> "GoalField":
        import skfmm

        t0 = time.perf_counter()
        h = space.h
        goal = np.asarray(goal[:3], float)
        axes = [space.lo[i] + h * np.arange(space.free.shape[i]) for i in range(3)]
        X, Y, Z = np.meshgrid(*axes, indexing="ij", sparse=True)
        r0 = 1.5 * h
        phi = np.sqrt((X - goal[0]) ** 2 + (Y - goal[1]) ** 2 + (Z - goal[2]) ** 2) - r0
        d = skfmm.distance(np.ma.MaskedArray(phi, ~space.free), dx=h)
        d = np.ma.filled(d, np.inf).astype(np.float32) + r0
        n = space.near
        off = ~space.free | ~np.isfinite(d)
        moved = np.sqrt(((np.indices(d.shape, dtype=np.float32) - n) ** 2).sum(0)) * h
        d = np.where(off, d[n[0], n[1], n[2]] + moved, d).astype(np.float32)
        return cls(space, goal, d, time.perf_counter() - t0)

    def value(self, pts) -> np.ndarray:
        """d_g at each point (n, 3+)."""
        from scipy import ndimage

        pts = np.atleast_2d(np.asarray(pts, float))[:, :3]
        v = ndimage.map_coordinates(self.d, self.space.index(pts).T, order=1, mode="nearest")
        eu = np.linalg.norm(pts - self.goal, axis=1)
        return np.where(eu < 3 * self.space.h, eu, np.maximum(v, eu))

    def path_from(self, p, max_steps: int = 2000) -> np.ndarray:
        """A shortest path from p to the goal, walking down the field voxel by voxel (for display)."""
        sp = self.space
        shape = np.array(self.d.shape)
        i = np.clip(np.round(sp.index(p)[0]).astype(int), 0, shape - 1)
        pts = [np.asarray(p[:3], float)]
        if not sp.free[tuple(i)]:  # start from the nearest free voxel
            i = sp.near[:, i[0], i[1], i[2]].astype(int)
            pts.append(sp.lo + i * sp.h)
        for _ in range(max_steps):
            if np.linalg.norm(sp.lo + i * sp.h - self.goal) < 3 * sp.h:
                break
            nb = np.clip(i + _OFFSETS, 0, shape - 1)
            # only through free voxels: values off the free space are filled in from the nearest free voxel,
            # which can lie on the far side of a thin wall
            vals = np.where(sp.free[nb[:, 0], nb[:, 1], nb[:, 2]], self.d[nb[:, 0], nb[:, 1], nb[:, 2]], np.inf)
            j = int(np.argmin(vals))
            if vals[j] >= self.d[tuple(i)]:
                break
            i = nb[j]
            pts.append(sp.lo + i * sp.h)
        pts.append(self.goal)
        pts = np.array(pts)
        # keep every 3rd voxel step: enough to draw
        return np.vstack([pts[:-1:3], pts[-1:]]) if len(pts) > 3 else pts
