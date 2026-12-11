"""Recognizers: each provides `pseudocode(...)` (the code the debugger shows) and an
instrumented `run(context, sink)` that emits one event before every line."""

from . import mirroring2016

RECOGNIZERS = {
    "online_goal_mirroring": mirroring2016,
}
