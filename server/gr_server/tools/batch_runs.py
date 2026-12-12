"""Run every problem of experiments under every variant, repeatedly and with several seeds.

The passes run in this order: for each seed, `--repeats` passes over everything
(every experiment, variant and problem), then the next seed. With the defaults
(3 seeds × 3 repeats) every problem and variant is run 9 times. Repeats with one
seed are not identical: the planner works under a time limit, so its results
depend on timing as well as on the seed.

Results go to experiments/<experiment>/batches/<batch>/:
  batch.json   what was run: seeds, repeats, variants, configuration, machine, start and end
  runs.jsonl   one line per finished run (no trace): measures, ranks of the true goal,
               planner calls and time, pruned goals
  errors.jsonl one line per failed run

Each run is a fresh process (OMPL's seed is per process). Lines are appended as
runs finish, so the batch can be watched while it runs, and running the same
command again resumes it: runs already in runs.jsonl are skipped.

Usage:
  uv run python -m gr_server.tools.batch_runs [--experiments 2016_mor 2017_mor ...]
      [--seeds 1 2 3] [--repeats 3] [--workers 15] [--batch reproduce]
      [--variants baseline both] [--problems N]   (N: only the first N problems, for a quick check)
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import platform
import subprocess
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from ..paths import DATASETS_DIR, EXPERIMENTS_DIR, REPO_ROOT

# Measures and statistics kept per run; the full ranking per observation is left out.
KEEP = ("problem", "true_goal", "tag", "options", "seed", "observations", "n_goals", "ranks_true", "measures",
        "pruned", "planner_calls", "planning_time", "wall_time")


def variants_of(rec) -> list[dict]:
    """The recognizer's named variants (presets), or every combination of its options."""
    from ..engine.recognizers.base import option_combinations

    if rec.PRESETS:
        return [{"id": p["id"], "options": p["options"]} for p in rec.PRESETS]
    return [{"id": rec.run_tag(c), "options": c} for c in option_combinations(rec.OPTIONS)]


def _worker(task: dict) -> dict:
    from ..engine.runner import recognize

    try:
        summary = recognize(task["cfg"], task["problem"], lambda _e: None)
        return {"ok": True, "task": task, "line": {
            "variant": task["variant"], "seed": task["cfg"]["seed"], "repeat": task["repeat"],
            **{k: summary[k] for k in KEEP},
            "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }}
    except Exception as exc:  # noqa: BLE001 - recorded, the batch goes on
        return {"ok": False, "task": task, "error": str(exc), "traceback": traceback.format_exc()}


def _key(problem: str, variant: str, seed: int, repeat: int) -> tuple:
    return (problem, variant, int(seed), int(repeat))


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main() -> None:
    from ..engine.recognizers import RECOGNIZERS
    from ..engine.runner import resolve_config

    ap = argparse.ArgumentParser()
    ap.add_argument("--experiments", nargs="*", default=None, help="default: every experiment with a dataset")
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=15,
                    help="parallel runs; keep it at most the physical core count, as planners have a time limit")
    ap.add_argument("--batch", default="reproduce", help="batch name (a folder under each experiment's batches/)")
    ap.add_argument("--variants", nargs="*", default=None, help="only these variant ids")
    ap.add_argument("--problems", type=int, default=None, help="only the first N problems of each experiment")
    args = ap.parse_args()

    exp_ids = args.experiments or sorted(
        d.name for d in EXPERIMENTS_DIR.iterdir() if (d / "experiment.json").is_file())

    # Plan every experiment's work and open its output files.
    plans = {}
    for eid in exp_ids:
        try:
            cfg = resolve_config(eid)
        except ValueError as exc:
            print(f"skipping {eid}: {exc}", flush=True)
            continue
        rec = RECOGNIZERS[cfg["recognizer"]]
        variants = [v for v in variants_of(rec) if not args.variants or v["id"] in args.variants]
        problems = [p["id"] for p in json.loads(
            (DATASETS_DIR / cfg["observations"] / "dataset.json").read_text(encoding="utf-8"))["problems"]]
        if args.problems:
            problems = problems[: args.problems]
        bdir = EXPERIMENTS_DIR / eid / "batches" / args.batch
        bdir.mkdir(parents=True, exist_ok=True)
        done = set()
        if (bdir / "runs.jsonl").is_file():
            for line in (bdir / "runs.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    done.add(_key(r["problem"], r["variant"], r["seed"], r["repeat"]))
        meta_path = bdir / "batch.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {
            "batch": args.batch, "experiment": eid, "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        meta.update({
            "seeds": args.seeds, "repeats": args.repeats, "variants": variants, "problems": len(problems),
            "config": cfg, "workers": args.workers, "git_commit": _git_commit(),
            "machine": {"cpu": platform.processor() or platform.machine(), "cpus": os.cpu_count(),
                        "python": platform.python_version()},
            "finished": None,
        })
        meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        plans[eid] = {"cfg": cfg, "variants": variants, "problems": problems, "dir": bdir, "done": done, "meta": meta}

    # Passes: seed, then repeat, then experiment, variant and problem.
    tasks = []
    for seed in args.seeds:
        for repeat in range(1, args.repeats + 1):
            for eid, pl in plans.items():
                for v in pl["variants"]:
                    for prob in pl["problems"]:
                        if _key(prob, v["id"], seed, repeat) in pl["done"]:
                            continue
                        tasks.append({"experiment": eid, "problem": prob, "variant": v["id"], "repeat": repeat,
                                      "cfg": {**pl["cfg"], **v["options"], "seed": seed, "trace_plans": False}})
    total_done = sum(len(p["done"]) for p in plans.values())
    print(f"{len(tasks)} runs to do ({total_done} already done) on {args.workers} workers: "
          + ", ".join(f"{e}: {len(p['variants'])} variants × {len(p['problems'])} problems" for e, p in plans.items()),
          flush=True)

    t0 = time.time()
    failed = 0
    if tasks:
        ctx = mp.get_context("fork")
        with ctx.Pool(processes=min(args.workers, len(tasks)), maxtasksperchild=1) as pool:
            for i, res in enumerate(pool.imap_unordered(_worker, tasks, chunksize=1), 1):
                t = res["task"]
                bdir = plans[t["experiment"]]["dir"]
                if res["ok"]:
                    with (bdir / "runs.jsonl").open("a", encoding="utf-8") as f:
                        f.write(json.dumps(res["line"], separators=(",", ":")) + "\n")
                    m = res["line"]["measures"]
                    status = (f"conv {m['convergence']:.2f} first {m['ranked_first']:.2f} "
                              f"calls {res['line']['planner_calls']} {res['line']['planning_time']:.1f}s")
                else:
                    failed += 1
                    with (bdir / "errors.jsonl").open("a", encoding="utf-8") as f:
                        f.write(json.dumps({**{k: t[k] for k in ("problem", "variant", "repeat")},
                                            "seed": t["cfg"]["seed"], "error": res["error"],
                                            "traceback": res["traceback"]}) + "\n")
                    status = f"FAILED: {res['error']}"
                el = time.time() - t0
                eta = el / i * (len(tasks) - i)
                print(f"[{i}/{len(tasks)}] {t['experiment']} seed {t['cfg']['seed']} rep {t['repeat']} "
                      f"{t['variant']} {t['problem']}: {status}  ({el / 3600:.2f} h, about {eta / 3600:.1f} h left)",
                      flush=True)

    for pl in plans.values():
        pl["meta"]["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (pl["dir"] / "batch.json").write_text(json.dumps(pl["meta"], indent=1) + "\n", encoding="utf-8")
    print(f"done: {len(tasks) - failed} runs, {failed} failed, {(time.time() - t0) / 3600:.2f} h", flush=True)


if __name__ == "__main__":
    main()
