"""Vector recognizer (Tesch et al. 2024): time-matched distance to reference trajectories."""

import numpy as np
import pytest

from gr_server.engine.recognizers import vector
from gr_server.engine.recognizers.base import Context


def _ctx(refs_k: int, monkeypatch, true_goal="A"):
    I = (0.0, 0.0, 0.0, 0, 0, 0, 1)
    goals = {"A": (100.0, 0.0, 0.0, 0, 0, 0, 1), "B": (0.0, 100.0, 0.0, 0, 0, 0, 1)}
    rng = np.random.default_rng(0)

    def line(goal):
        pts = np.linspace([0, 0, 0], goal[:3], 11)
        pts[1:-1] += rng.normal(0, 2, pts[1:-1].shape)
        return np.c_[pts, np.zeros((11, 3)), np.ones(11)]

    refs = {(vector._key(I), vector._key(g)): [{"poses": line(g), "time": 5.0, "id": f"{n}{j}"} for j in range(refs_k)]
            for n, g in goals.items()}
    monkeypatch.setattr(vector, "_references", lambda _ds: refs)
    target = goals[true_goal]
    obs = [tuple(np.r_[np.asarray(target[:3]) * f, [0, 0, 0, 1]]) for f in (0.1, 0.2, 0.3, 0.4)]
    return Context(goals=goals, start=I, observations=obs, true_goal=true_goal, plan=None, path_cost=None,
                   params={"vector_k": str(refs_k), "trace_plans": False}, tie_break=list(goals))


@pytest.mark.parametrize("k,goal", [(1, "A"), (5, "A"), (5, "B")])
def test_recognizes_the_goal_followed(k, goal, monkeypatch):
    out = vector.run(_ctx(k, monkeypatch, goal), lambda e: None)
    assert out["ranks_true"] == [1, 1, 1, 1]
    assert out["planner_calls"] == 2 * k and out["planning_time"] >= 10.0 * k


def test_time_matching_clamps_at_the_end():
    pts = np.array([[0.0, 0, 0], [10, 0, 0]])
    arc = np.array([0.0, 10.0])
    assert np.allclose(vector._at(pts, arc, 4.0), [4, 0, 0])
    assert np.allclose(vector._at(pts, arc, 25.0), [10, 0, 0])


def test_too_few_references_is_an_error(monkeypatch):
    ctx = _ctx(1, monkeypatch)
    ctx.params["vector_k"] = "5"
    with pytest.raises(ValueError, match="reference trajectories"):
        vector.run(ctx, lambda e: None)
