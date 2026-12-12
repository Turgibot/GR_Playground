"""The 2017 recognizer's control flow, with a fake planner: straight lines, cost = length."""

import math

import numpy as np
import pytest

from gr_server.engine.recognizers import recognition2017 as rec
from gr_server.engine.recognizers.base import Context, PlanOutcome


def pose(x, y, z=0.0):
    return (float(x), float(y), float(z), 0.0, 0.0, 0.0, 1.0)


def line_plan(a, b):
    poses = np.array([a, b], dtype=float)
    return PlanOutcome(poses=poses, cost=float(np.linalg.norm(poses[1, :3] - poses[0, :3])), solved=True, time=0.001)


def length(pts):
    pts = np.asarray(pts, dtype=float)[:, :3]
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()) if len(pts) > 1 else 0.0


# Start at the origin, walk east towards E; W is behind, N is to the side.
GOALS = {"E": pose(100, 0), "N": pose(0, 100), "W": pose(-100, 0)}
OBS = [pose(10 * k, 0) for k in range(1, 11)]


def run(**params):
    events = []
    ctx = Context(goals=GOALS, start=pose(0, 0), observations=OBS, true_goal="E", plan=line_plan,
                  path_cost=length, params=params, tie_break=list(GOALS))
    return rec.run(ctx, events.append), events


def lines(events):
    return [e["line"] for e in events if e["phase"] == "line"]


def test_baseline_calls_the_planner_like_2016():
    # Theorem 1: recompute always, never prune -> |G|(1 + |O|) planner calls.
    result, events = run(recompute="always", prune="never")
    G, N = len(GOALS), len(OBS)
    assert result["planner_calls"] == G * (1 + N)
    assert lines(events)[: 3 * G + 2] == [1, 2] + [3, 4, 5] * G
    per_obs = [6, 7, 23] + [8, 9, 25, 12] * G + [16, 17, 18] * G + [19, 20] * G + [21]
    assert lines(events)[3 * G + 2:] == per_obs * N
    assert result["ranks_true"][-1] == 1


def test_never_recompute_plans_once_per_goal():
    # Theorem 2: |G| planner calls; suffixes are trimmed instead.
    result, events = run(recompute="never", prune="never")
    assert result["planner_calls"] == len(GOALS)
    trimmed = [p for e in events for p in e.get("plans", []) if p.get("source") == "trimmed"]
    assert len(trimmed) == len(GOALS) * len(OBS)
    # A trimmed suffix starts at the observation it was trimmed for.
    for p in trimmed:
        assert p["poses"][0][:3] == pytest.approx(list(OBS[p["t"] - 1][:3]))
    # Walking straight at E: E's trimmed suffix has exactly the remaining distance.
    last_e = [p for p in trimmed if p["goal"] == "E"][-1]
    assert last_e["cost"] == pytest.approx(0.0)
    assert result["ranks_true"] == [1] * len(OBS)


def test_closest_plan_recomputes_only_when_needed():
    result, _ = run(recompute="closest_plan", prune="never")
    # First observation: no top goal yet, so the planner runs; after that the
    # observations stay on E's plan, so it never runs again.
    assert result["planner_calls"] == len(GOALS) * 2
    assert result["ranks_true"] == [1] * len(OBS)


def test_angle_pruning_drops_the_goal_behind():
    result, events = run(recompute="always", prune="angle")
    # W lies behind the first move (180°) and is pruned at once. N is at 90° at first;
    # from x = 60 on (the previous observation for o_7) the walk turns more than 120°
    # away from N's plan: cos α = -x / √(x² + 100²) < -0.5 once x > 57.7.
    assert result["pruned"] == {"W": 1, "N": 7}
    assert 10 in lines(events)
    # Pruned goals are not planned for again: t = 1..6 plan for E and N, t = 7..10 for E.
    assert result["planner_calls"] == len(GOALS) + 2 * 6 + 4
    assert all(r[-1] == "W" for r in result["rankings"])
    assert all(r == ["E", "N", "W"] for r in result["rankings"][6:])
    angles = [e["changes"]["goals"]["W"]["angle"] for e in events if "W" in e["changes"].get("goals", {}) and "angle" in e["changes"]["goals"]["W"]]
    assert angles[0] == pytest.approx(180.0)


def test_never_prunes_the_last_goal():
    events = []
    ctx = Context(goals={"W": pose(-100, 0)}, start=pose(0, 0), observations=OBS[:3], true_goal="W",
                  plan=line_plan, path_cost=length, params={"prune": "angle"}, tie_break=["W"])
    result = rec.run(ctx, events.append)
    assert result["pruned"] == {}


def test_probabilities_sum_to_one_and_scores_follow_the_ratio():
    result, events = run(recompute="always", prune="never")
    state = {}
    for e in events:
        for g, ch in e["changes"].get("goals", {}).items():
            state.setdefault(g, {}).update(ch)
    assert sum(s["P"] for s in state.values()) == pytest.approx(1.0, abs=1e-5)
    # At the end the walker stands on E: cost(m_E) = cost(i_E), score 1.
    assert state["E"]["score"] == pytest.approx(1.0)
    # N: ideal 100, observed prefix 100, then 100·√2 to N.
    assert state["N"]["score"] == pytest.approx(100 / (100 + 100 * math.sqrt(2)), rel=1e-4)


def test_pseudocode_follows_the_options():
    base = {"recompute": "always", "prune": "never", "scoring": "ratio"}
    text = {l["line"]: l["text"] for l in rec.pseudocode(base)}
    assert text[23] == "return true" and text[25] == "return false"
    text = {l["line"]: l["text"] for l in rec.pseudocode({**base, "prune": "angle", "prune_angle": 90})}
    assert "90°" in text[25]
    assert rec.run_tag(base) == "baseline"
    assert rec.run_tag({**base, "recompute": "closest_plan", "prune": "angle"}) == "both"
    with pytest.raises(ValueError):
        rec.pseudocode({**base, "prune": "sometimes"})
