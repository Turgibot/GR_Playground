"""Planning runs in a subprocess: importing OMPL crashes Python at exit."""

import json
import subprocess
import sys

SCRIPT = r"""
import json
from gr_server.engine import clean_exit
from gr_server.engine.planning import PlannerOptions, plan, seed_process
from gr_server.engine.scene import identity_pose, load_scene
seed_process(3)
s = load_scene("cubicles")
d = s.definition["ompl_default_problem"]
out = {}
for name in ("TRRT", "RRTstar"):
    r = plan(s, identity_pose(*d["start"]), identity_pose(*d["goal"]), PlannerOptions(name, 1.0, True))
    out[name] = {"solved": r.solved, "exact": r.exact, "length": r.length,
                 "all_valid": all(s.is_valid(tuple(p)) for p in r.poses),
                 "starts": list(r.poses[0][:3]), "ends": list(r.poses[-1][:3])}
print(json.dumps(out))
clean_exit()
"""


def test_trrt_and_rrtstar_solve_default_cubicles_problem():
    proc = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    for name, r in results.items():
        assert r["solved"] and r["exact"], name
        assert r["all_valid"], name
        assert r["length"] > 200.0, name  # straight-line distance is ~205 and walls are in the way
        assert abs(r["starts"][0] - (-4.96)) < 1e-6 and abs(r["ends"][0] - 200.0) < 1e-6, name
