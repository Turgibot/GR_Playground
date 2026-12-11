"""End-to-end: run the recognizer in its own process and check the recorded trace."""

import shutil
import time

import pytest

from gr_server.engine.runner import read_trace, run_status, runs_dir, start_run
from gr_server.paths import DATASETS_DIR

pytestmark = pytest.mark.skipif(
    not (DATASETS_DIR / "2016_mor_rrtstar" / "dataset.json").is_file(), reason="dataset not generated"
)


@pytest.fixture
def quick_run():
    run = start_run("2016_mor", "B_optimal", {"seed": 1, "observation_sampling": "even:2", "planner_time_limit": 0.5})
    rdir = runs_dir("2016_mor") / run["id"]
    try:
        deadline = time.time() + 120
        while run_status(rdir) == "running" and time.time() < deadline:
            time.sleep(0.2)
        yield run, rdir
    finally:
        shutil.rmtree(rdir)


def fold(events):
    state = {"goals": {}}
    for e in events:
        for k, v in e["changes"].items():
            if k == "goals":
                for g, ch in v.items():
                    state["goals"].setdefault(g, {}).update(ch)
            else:
                state[k] = v
    return state


def test_run_records_every_line(quick_run):
    run, rdir = quick_run
    assert run_status(rdir) == "done", (rdir / "error.json").read_text() if (rdir / "error.json").is_file() else ""
    events = read_trace(rdir)
    G, T = 6, 2
    lines = [e["line"] for e in events if e["phase"] == "line"]
    # lines 1-2 once per goal; per t: 3, 4, then (5, 6, 7) per goal, then 8
    assert lines == [1, 2] * G + ([3, 4] + [5, 6, 7] * G + [8]) * (T + 1)
    # |G| ideal plans + |G| suffix plans per iteration t = 0..T, i.e. |G|(2 + |O|).
    # (The paper counts |G|(1 + |O|): its t = 0 iteration, before any observation, is not counted.)
    assert events[-1]["planner_calls"] == G * (1 + (T + 1))
    assert [e["seq"] for e in events] == list(range(len(events)))

    state = fold(events)
    assert state["t"] == T
    assert sum(g["P"] for g in state["goals"].values()) == pytest.approx(1.0, abs=1e-5)
    assert sorted(g["rank"] for g in state["goals"].values()) == list(range(1, G + 1))
    plans = [p for e in events for p in e.get("plans", [])]
    assert len(plans) == events[-1]["planner_calls"] and all(p["solved"] for p in plans)

    import json
    summary = json.loads((rdir / "summary.json").read_text())
    assert len(summary["rankings"]) == T and summary["n_goals"] == G
    assert [r.index(summary["true_goal"]) + 1 for r in summary["rankings"]] == summary["ranks_true"]
