"""Geodesic fields and the field recognizer, on a small synthetic scene: a room split by a wall with one opening."""

from types import SimpleNamespace

import numpy as np
import pytest

from gr_server.engine.fields import FreeSpace, GoalField
from gr_server.engine.recognizers import geodesic as rec
from gr_server.engine.recognizers.base import Context


def pose(x, y, z=0.0):
    return (float(x), float(y), float(z), 0.0, 0.0, 0.0, 1.0)


def wall_scene():
    """Bounds [-100, 100] x [-100, 100] x [-20, 20]; a wall at x = 0 for y < 40 (the opening is y > 40)."""
    a, b, c, d = (0, -100, -20), (0, 40, -20), (0, 40, 20), (0, -100, 20)
    tris = np.array([[a, b, c], [a, c, d]], dtype=float)
    return SimpleNamespace(env_triangles=tris, bounds_min=np.array([-100.0, -100, -20]),
                           bounds_max=np.array([100.0, 100, 20]))


@pytest.fixture(scope="module")
def space():
    return FreeSpace.build(wall_scene(), h=2.0, clearance=2.0, anchors=[pose(-50, -50), pose(50, -50)])


def test_field_goes_around_the_wall(space):
    f = GoalField.build(space, pose(50, -50))
    d = float(f.value(pose(-50, -50))[0])
    detour = 2 * np.hypot(50, 90)  # through the opening's corner at (0, 40)
    assert d > 150  # far more than the straight 100
    assert abs(d - detour) / detour < 0.08


def test_field_is_exact_near_the_goal(space):
    f = GoalField.build(space, pose(50, -50))
    assert f.value(pose(50, -50))[0] == pytest.approx(0.0, abs=1e-9)
    assert f.value(pose(55, -50))[0] == pytest.approx(5.0, abs=1e-6)


def test_path_from_reaches_the_goal_through_the_opening(space):
    f = GoalField.build(space, pose(50, -50))
    path = f.path_from(pose(-50, -50))
    assert np.allclose(path[-1], [50, -50, 0])
    # where the path crosses x = 0, it is in the opening (y > 40, less a voxel)
    a, b = path[:-1], path[1:]
    cross = (a[:, 0] < 0) & (b[:, 0] >= 0)
    assert cross.sum() == 1
    assert max(a[cross][0, 1], b[cross][0, 1]) > 38


def context(observations, true_goal, evidence):
    goals = {"E": pose(80, -80), "N": pose(-80, 80), "S": pose(-80, -95)}
    return Context(goals=goals, start=pose(-80, -80), observations=observations, true_goal=true_goal,
                   plan=None, path_cost=None, params={"evidence": evidence, "field_voxel": 2.0, "field_clearance": 2.0},
                   tie_break=list(goals), scene=wall_scene())


@pytest.mark.parametrize("evidence", ["cost_difference", "heading"])
def test_recognizes_a_goal_behind_the_wall(evidence):
    # Walk from (-80, -80) up to the opening and through it towards E.
    route = [(-60, -50), (-40, -20), (-20, 10), (-5, 40), (10, 40), (30, 10), (50, -30), (70, -65), (80, -80)]
    events = []
    out = rec.run(context([pose(x, y) for x, y in route], "E", evidence), events.append)
    assert out["planner_calls"] == 0
    assert out["ranks_true"][-1] == 1
    assert out["ranks_true"][4:] == [1] * (len(route) - 4)  # through the opening, only E fits
    assert events[0]["phase"] == "start" and events[-1]["phase"] == "done"


def test_options_and_pseudocode():
    for p in rec.PRESETS:
        lines = rec.pseudocode({**p["options"], "field_voxel": 4, "field_clearance": 12})
        assert lines[0]["text"].startswith("F ← free voxels (4 units)")
        assert rec.run_tag(p["options"]) == p["id"]
    with pytest.raises(ValueError):
        rec.pseudocode({"evidence": "nope"})
