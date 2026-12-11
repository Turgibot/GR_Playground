"""Simulation engine: scenes, collision checking, planning, recognizers.

Importing OMPL makes the Python interpreter crash at shutdown (OMPL 1.7.0
wheels, double free in a static destructor). Scripts that plan should end with
`gr_server.engine.clean_exit()`; long-running planning happens in worker
processes, where an exit-time crash is harmless.
"""

import os
import sys


def clean_exit(code: int = 0) -> None:
    """Flush output and leave without running OMPL's crashing destructors."""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
