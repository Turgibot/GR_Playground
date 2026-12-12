"""Recognizers. Each module provides what recognizers/base.py describes: its options,
pseudocode, a variables view for the debugger, and an instrumented `run`."""

from . import geodesic, mirroring2016, recognition2017, vector

RECOGNIZERS = {
    "online_goal_mirroring": mirroring2016,
    "online_goal_recognition": recognition2017,
    "geodesic_field": geodesic,
    "vector": vector,
}
