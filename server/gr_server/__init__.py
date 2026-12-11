"""GR Playground server package."""

import os
import sys

# The server is a self-contained uv project pinned to Python 3.11. A PYTHONPATH
# set by other tooling (e.g. ROS, which adds its Python 3.12 packages) would put
# foreign packages ahead of ours on sys.path, so drop those entries.
_foreign = {p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p}
if _foreign:
    sys.path[:] = [p for p in sys.path if p not in _foreign]
