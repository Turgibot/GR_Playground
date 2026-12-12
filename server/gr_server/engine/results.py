"""An experiment's results: its batch runs grouped by variant, as mean and standard deviation.

Batch runs (gr_server.tools.batch_runs) are the experiment's results: every problem
under every variant, for several seeds and repeats. A *pass* is one seed and repeat
over all problems; how much a variant's mean moves from pass to pass shows how well
the experiment's numbers reproduce. Runs made one at a time from the Simulation page
are listed separately and not averaged in.

Measures and their units (the papers' tables use the same):
  convergence, ranked_first, auc   percent (runs store fractions)
  planner_calls                    calls
  planning_time                    seconds spent in planner calls
"""

from __future__ import annotations

import json
import math
from pathlib import Path

MEASURES = [
    {"id": "convergence", "label": "Convergence", "unit": "%", "better": "higher",
     "description": "Share of the observations still to come when the true goal reaches rank 1 and stays there (0 if it never does)."},
    {"id": "ranked_first", "label": "Ranked first", "unit": "%", "better": "higher",
     "description": "Share of observations at which the true goal is ranked first."},
    {"id": "auc", "label": "1 − normalized AUC", "unit": "%", "better": "higher",
     "description": "1 minus the area under the true goal's rank curve, relative to always ranking it last."},
    {"id": "planner_calls", "label": "Planner calls", "unit": "", "better": "lower",
     "description": "Planner calls made during recognition."},
    {"id": "planning_time", "label": "Planner run-time", "unit": "s", "better": "lower",
     "description": "Total time spent in planner calls during recognition."},
]
_PERCENT = {"convergence", "ranked_first", "auc"}
_IDS = [m["id"] for m in MEASURES]


def run_values(run: dict) -> dict[str, float]:
    """One run's measures, in the units above."""
    m = run.get("measures", {})
    out = {k: 100.0 * m[k] for k in _PERCENT if k in m}
    for k in ("planner_calls", "planning_time"):
        if k in run:
            out[k] = float(run[k])
    return out


def mean_std(values: list[float]) -> dict:
    """Mean and sample standard deviation (None for a single value)."""
    n = len(values)
    mean = sum(values) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else None
    return {"mean": mean, "std": std, "n": n}


def _stats(values: list[dict[str, float]]) -> dict:
    return {m: mean_std(vs) for m in _IDS if (vs := [v[m] for v in values if m in v])}


def variant_label(rec, tag: str, options: dict | None) -> str:
    for p in getattr(rec, "PRESETS", []):
        if p["id"] == tag:
            return p["label"]
    if options:
        names = {k: {o["id"]: o["label"] for o in opts} for k, opts in rec.OPTIONS.items()}
        return " · ".join(names.get(k, {}).get(v, v) for k, v in options.items())
    return tag


# runs.jsonl grows while a batch runs: keep what was read and read only the new lines.
_cache: dict[Path, tuple[int, list[dict]]] = {}


def _read_jsonl(path: Path) -> list[dict]:
    offset, rows = _cache.get(path, (0, []))
    size = path.stat().st_size
    if size < offset:  # rewritten
        offset, rows = 0, []
    if size > offset:
        with path.open("rb") as f:
            f.seek(offset)
            chunk = f.read()
        end = chunk.rfind(b"\n") + 1  # complete lines only
        rows = rows + [json.loads(line) for line in chunk[:end].splitlines() if line.strip()]
        offset += end
        _cache[path] = (offset, rows)
    return rows


def _batches(exp_dir: Path) -> list[tuple[dict, list[dict]]]:
    out = []
    root = exp_dir / "batches"
    for bdir in sorted(root.iterdir()) if root.is_dir() else []:
        if not (bdir / "batch.json").is_file():
            continue
        meta = json.loads((bdir / "batch.json").read_text(encoding="utf-8"))
        runs = _read_jsonl(bdir / "runs.jsonl") if (bdir / "runs.jsonl").is_file() else []
        out.append((meta, runs))
    return out


def _interactive(exp_dir: Path) -> list[dict]:
    rdir = exp_dir / "runs"
    return [
        json.loads((d / "summary.json").read_text(encoding="utf-8"))
        for d in sorted(rdir.iterdir()) if (d / "summary.json").is_file()
    ] if rdir.is_dir() else []


def experiment_results(exp_dir: Path, rec, problems_total: int | None) -> dict:
    batches = _batches(exp_dir)
    runs = [r for _, rs in batches for r in rs]

    groups: dict[str, list[dict]] = {}
    for r in runs:
        groups.setdefault(r["variant"], []).append(r)
    order = [p["id"] for p in getattr(rec, "PRESETS", [])]
    for meta, _ in batches:  # a batch lists its variants in run order
        order += [v["id"] for v in meta.get("variants", []) if v["id"] not in order]
    tags = sorted(groups, key=lambda t: (order.index(t) if t in order else len(order), t))

    variants = []
    for tag in tags:
        rs = groups[tag]
        options = rs[-1].get("options")
        values = [run_values(r) for r in rs]

        passes: dict[tuple, list[int]] = {}
        for i, r in enumerate(rs):
            passes.setdefault((r["seed"], r["repeat"]), []).append(i)
        n_problems = problems_total or len({r["problem"] for r in rs})
        pass_list = [
            {"seed": s, "repeat": k, "runs": len(ix), "complete": len(ix) >= n_problems,
             "measures": {m: st["mean"] for m, st in _stats([values[i] for i in ix]).items()}}
            for (s, k), ix in sorted(passes.items())
        ]
        complete = [p for p in pass_list if p["complete"]]

        seeds: dict[int, list[int]] = {}
        for i, r in enumerate(rs):
            seeds.setdefault(r["seed"], []).append(i)

        variants.append({
            "variant": tag,
            "label": variant_label(rec, tag, options),
            "options": options,
            "runs": len(rs),
            "problems": len({r["problem"] for r in rs}),
            "measures": _stats(values),
            "passes": pass_list,
            # Spread of the per-pass means over the complete passes: how well the experiment's numbers reproduce.
            "pass_spread": {
                m: {"min": min(v), "max": max(v), **mean_std(v)}
                for m in _IDS if len(v := [p["measures"][m] for p in complete if m in p["measures"]]) > 0
            },
            "seeds": [{"seed": s, "runs": len(ix), "measures": _stats([values[i] for i in ix])}
                      for s, ix in sorted(seeds.items())],
        })

    interactive = _interactive(exp_dir)
    return {
        "measures": MEASURES,
        "problems_total": problems_total,
        "batches": [{
            "batch": meta.get("batch"),
            "seeds": meta.get("seeds"),
            "repeats": meta.get("repeats"),
            "variants": [v["id"] for v in meta.get("variants", [])],
            "problems": meta.get("problems"),
            "runs_done": len(rs),
            "runs_total": len(meta.get("variants", [])) * (meta.get("problems") or 0)
                          * len(meta.get("seeds") or []) * (meta.get("repeats") or 0),
            "started": meta.get("started"),
            "finished": meta.get("finished"),
            # prune_angle only matters to recognizers that prune.
            "settings": {k: meta.get("config", {}).get(k) for k in
                         ("planner", "planner_time_limit", "observation_sampling", "cost", "prune_angle")
                         if k != "prune_angle" or "prune" in meta.get("config", {})},
            "git_commit": meta.get("git_commit"),
        } for meta, rs in batches],
        "variants": variants,
        "runs": [
            {"id": s["id"], "problem": s["problem"], "true_goal": s.get("true_goal"),
             "variant": s.get("tag") or s.get("scoring"), "seed": s.get("seed"), "observations": s.get("observations"),
             "created": s.get("created"), "values": run_values(s)}
            for s in interactive
        ],
    }
