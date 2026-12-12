import json

import pytest

from gr_server.engine.recognizers import recognition2017
from gr_server.engine.results import experiment_results, mean_std


def _batch(exp_dir, runs, name="b", problems=2, seeds=(1, 2), repeats=1):
    bdir = exp_dir / "batches" / name
    bdir.mkdir(parents=True)
    (bdir / "batch.json").write_text(json.dumps({
        "batch": name, "seeds": list(seeds), "repeats": repeats, "problems": problems,
        "variants": [{"id": "baseline"}, {"id": "both"}], "config": {"planner": "TRRT"}}))
    (bdir / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))


def _run(problem, variant, seed, repeat, conv, calls, options=None):
    return {"problem": problem, "variant": variant, "seed": seed, "repeat": repeat,
            "options": options or {"recompute": "always", "prune": "never", "scoring": "ratio"},
            "measures": {"convergence": conv, "auc": 0.5, "ranked_first": conv},
            "planner_calls": calls, "planning_time": calls / 10}


def test_mean_std_is_sample_std():
    assert mean_std([2.0, 4.0, 6.0]) == {"mean": 4.0, "std": 2.0, "n": 3}
    assert mean_std([5.0])["std"] is None


def test_batch_runs_grouped_by_variant_with_pass_spread(tmp_path):
    _batch(tmp_path, [
        _run("p1", "both", 1, 1, 0.2, 10), _run("p2", "both", 1, 1, 0.4, 30),  # pass (1,1): mean conv 30
        _run("p1", "both", 2, 1, 0.6, 10), _run("p2", "both", 2, 1, 0.6, 30),  # pass (2,1): mean conv 60
        _run("p1", "baseline", 1, 1, 0.5, 100),  # pass (1,1) of baseline: incomplete
    ])
    res = experiment_results(tmp_path, recognition2017, 2)

    assert [v["variant"] for v in res["variants"]] == ["baseline", "both"]
    both = res["variants"][1]
    assert (both["label"], both["runs"], both["problems"]) == ("Both", 4, 2)
    assert both["measures"]["convergence"]["mean"] == pytest.approx(45.0)  # percent
    assert both["measures"]["planner_calls"]["mean"] == 20.0
    spread = both["pass_spread"]["convergence"]
    assert (spread["min"], spread["max"], spread["n"]) == (pytest.approx(30.0), pytest.approx(60.0), 2)
    assert [s["seed"] for s in both["seeds"]] == [1, 2]
    baseline = res["variants"][0]
    assert baseline["passes"][0]["complete"] is False and baseline["pass_spread"] == {}
    assert res["batches"][0]["runs_done"] == 5 and res["batches"][0]["runs_total"] == 2 * 2 * 2 * 1


def test_runs_file_read_incrementally(tmp_path):
    _batch(tmp_path, [_run("p1", "both", 1, 1, 0.2, 10)])
    assert experiment_results(tmp_path, recognition2017, 2)["variants"][0]["runs"] == 1
    with (tmp_path / "batches" / "b" / "runs.jsonl").open("a") as f:
        f.write(json.dumps(_run("p2", "both", 1, 1, 0.4, 30)) + "\n" + '{"partial": ')  # a line being written
    assert experiment_results(tmp_path, recognition2017, 2)["variants"][0]["runs"] == 2


def test_custom_variant_label_names_its_options(tmp_path):
    opts = {"recompute": "closest_plan", "prune": "never", "scoring": "difference"}
    _batch(tmp_path, [_run("p1", "closest_plan_never_difference", 1, 1, 0.2, 10, opts)])
    v = experiment_results(tmp_path, recognition2017, None)["variants"][0]
    names = {k: {o["id"]: o["label"] for o in os} for k, os in recognition2017.OPTIONS.items()}
    assert v["label"] == " · ".join(names[k][opts[k]] for k in opts)
