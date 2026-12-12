"""Scene geometry must match OMPL.app's cubicles problem (no OMPL import here)."""

import json

import numpy as np
import pytest

from gr_server.engine.scene import identity_pose, load_scene
from gr_server.paths import SCENES_DIR


@pytest.fixture(scope="module")
def cubicles():
    return load_scene("cubicles")


def test_environment_bounds_equal_omplapp_volume(cubicles):
    pts = cubicles.env_triangles.reshape(-1, 3)
    np.testing.assert_allclose(pts.min(axis=0), cubicles.bounds_min, atol=0.01)
    np.testing.assert_allclose(pts.max(axis=0), cubicles.bounds_max, atol=0.01)


def test_robot_reference_point_is_omplapp_default_start(cubicles):
    # The robot file places the robot at OMPL.app's default start pose.
    np.testing.assert_allclose(cubicles.robot_center_in_file, cubicles.definition["ompl_default_problem"]["start"], atol=0.01)


def test_validity(cubicles):
    d = cubicles.definition["ompl_default_problem"]
    assert cubicles.is_valid(identity_pose(*d["start"]))
    assert cubicles.is_valid(identity_pose(*d["goal"]))
    assert not cubicles.is_valid(identity_pose(-300, 0, 5))  # inside the slab
    assert not cubicles.is_valid(identity_pose(400, 0, 50))  # out of bounds


def test_goalset_poses_are_valid(cubicles):
    for path in (SCENES_DIR / "cubicles" / "goalsets").glob("*.json"):
        gs = json.loads(path.read_text(encoding="utf-8"))
        items = gs["points"] if "points" in gs else [gs["start"], *gs["goals"]]
        for item in items:
            assert cubicles.is_valid(tuple(item["pose"])), f"{path.name}: {item['label']} is in collision"


def test_dataset_observations_are_collision_free(cubicles):
    """The recognizer plans from every observation, so none may be in collision."""
    from gr_server.engine.observations import SAMPLING_OPTIONS, sample
    from gr_server.paths import DATASETS_DIR

    diag = float(np.linalg.norm(cubicles.bounds_max - cubicles.bounds_min))
    for problem_file in DATASETS_DIR.glob("*/problems/*.json"):
        problem = json.loads(problem_file.read_text(encoding="utf-8"))
        for opt in SAMPLING_OPTIONS:
            for o in sample(problem["path"], opt["id"], bounds_diagonal=diag):
                assert cubicles.is_valid(tuple(o["pose"])), f"{problem_file.parent.parent.name}/{problem['id']} {opt['id']} #{o['index']}"
