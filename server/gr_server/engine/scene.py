"""Scenes: environment and robot meshes, bounds, and collision checking.

Meshes are read with pycollada and converted to OMPL.app's frame. OMPL.app loads
meshes with assimp, which honours COLLADA's up-axis tag: for these Z_UP files a
file point (x, y, z) becomes (x, z, -y). In that frame z points up (checked: the
converted environment bounds equal the "volume" of OMPL.app's cubicles.cfg).
A pose is (x, y, z, qx, qy, qz, qw): the position of the robot's reference
point (see scene.json "robot.center") and a unit quaternion.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import collada
import fcl
import numpy as np

from .assets import asset_path, scene_definition

Pose = tuple[float, float, float, float, float, float, float]


def identity_pose(x: float, y: float, z: float) -> Pose:
    return (float(x), float(y), float(z), 0.0, 0.0, 0.0, 1.0)


def read_collada_triangles(path) -> np.ndarray:
    """All triangles of a COLLADA file as an (N, 3, 3) array in OMPL.app's frame (node transforms applied)."""
    dae = collada.Collada(str(path), ignore=[collada.common.DaeUnsupportedError, collada.common.DaeBrokenRefError])
    tris = []
    for geom in dae.scene.objects("geometry"):
        for prim in geom.primitives():
            if isinstance(prim, collada.triangleset.BoundTriangleSet):
                tris.append(prim.vertex[prim.vertex_index])
            elif isinstance(prim, (collada.polylist.BoundPolylist, collada.polygons.BoundPolygons)):
                ts = prim.triangleset()
                tris.append(ts.vertex[ts.vertex_index])
    if not tris:
        raise ValueError(f"No triangles in {path}")
    t = _drop_duplicate_triangles(np.concatenate(tris).astype(np.float64))
    up = dae.assetInfo.upaxis
    if up == collada.asset.UP_AXIS.Z_UP:
        return np.stack([t[..., 0], t[..., 2], -t[..., 1]], axis=-1)
    if up in (collada.asset.UP_AXIS.Y_UP, None):
        return t
    raise ValueError(f"Unsupported COLLADA up axis {up!r} in {path}")


def _drop_duplicate_triangles(t: np.ndarray) -> np.ndarray:
    """Remove triangles that repeat another one's corners in any order.

    The cubicles file instantiates every object twice (e.g. nodes ID27 and ID27_1).
    Duplicates change nothing for collision checking but double-draw in 3D views.
    """
    key = np.sort(t.round(6).reshape(len(t), -1).reshape(len(t), 3, 3).tolist(), axis=1).reshape(len(t), -1)
    _, keep = np.unique(key, axis=0, return_index=True)
    return t[np.sort(keep)]


def _bvh(triangles: np.ndarray) -> fcl.BVHModel:
    verts = triangles.reshape(-1, 3)
    faces = np.arange(len(verts)).reshape(-1, 3)
    model = fcl.BVHModel()
    model.beginModel(len(verts), len(faces))
    model.addSubModel(verts, faces)
    model.endModel()
    return model


@dataclass
class Scene:
    id: str
    definition: dict
    env_triangles: np.ndarray  # (N, 3, 3), world frame
    robot_triangles: np.ndarray  # (M, 3, 3), robot frame (reference point at origin)
    robot_center_in_file: np.ndarray  # where the reference point sits in the robot file
    bounds_min: np.ndarray
    bounds_max: np.ndarray

    def __post_init__(self) -> None:
        self._env = fcl.CollisionObject(_bvh(self.env_triangles), fcl.Transform())
        self._robot = fcl.CollisionObject(_bvh(self.robot_triangles), fcl.Transform())
        self._request = fcl.CollisionRequest()
        self.checks = 0  # collision checks performed (for statistics)

    def in_bounds(self, pose: Pose) -> bool:
        p = np.asarray(pose[:3])
        return bool(np.all(p >= self.bounds_min) and np.all(p <= self.bounds_max))

    def in_collision(self, pose: Pose) -> bool:
        x, y, z, qx, qy, qz, qw = pose
        # fcl takes quaternions as (w, x, y, z)
        self._robot.setTransform(fcl.Transform(np.array([qw, qx, qy, qz]), np.array([x, y, z])))
        self.checks += 1
        return fcl.collide(self._robot, self._env, self._request, fcl.CollisionResult()) > 0

    def is_valid(self, pose: Pose) -> bool:
        return self.in_bounds(pose) and not self.in_collision(pose)

    def robot_triangles_at(self, pose: Pose) -> np.ndarray:
        """Robot triangles placed at a pose (world frame), e.g. for drawing."""
        x, y, z, qx, qy, qz, qw = pose
        rot = _quat_to_matrix(qx, qy, qz, qw)
        return self.robot_triangles @ rot.T + np.array([x, y, z])


def _quat_to_matrix(x: float, y: float, z: float, w: float) -> np.ndarray:
    n = np.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


@lru_cache(maxsize=None)
def load_scene(scene_id: str) -> Scene:
    definition = scene_definition(scene_id)
    env = read_collada_triangles(asset_path(scene_id, "environment"))
    robot = read_collada_triangles(asset_path(scene_id, "robot"))

    center_rule = definition["robot"]["center"]
    if center_rule != "vertex_mean":
        raise ValueError(f"Unsupported robot center rule: {center_rule}")
    # OMPL.app averages the mesh's vertices after assimp has merged identical ones,
    # so each distinct vertex counts once (checked: this reproduces the start pose
    # of OMPL.app's cubicles.cfg, where the robot sits in its file).
    center = np.unique(robot.reshape(-1, 3).round(6), axis=0).mean(axis=0)

    return Scene(
        id=scene_id,
        definition=definition,
        env_triangles=env,
        robot_triangles=robot - center,
        robot_center_in_file=center,
        bounds_min=np.array(definition["bounds"]["min"], dtype=float),
        bounds_max=np.array(definition["bounds"]["max"], dtype=float),
    )
