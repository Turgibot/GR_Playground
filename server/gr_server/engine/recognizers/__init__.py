"""Recognizers. Each module provides what recognizers/base.py describes: its options,
pseudocode, a variables view for the debugger, and an instrumented `run`."""

from . import mirroring2016, recognition2017

RECOGNIZERS = {
    "online_goal_mirroring": mirroring2016,
    "online_goal_recognition": recognition2017,
}
