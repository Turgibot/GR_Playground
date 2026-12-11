"""Recognition measures from the rank of the true goal after each observation.

`ranks[i]` is the true goal's rank (1 = top) after observation i + 1, for the
observations 1..N (the t = 0 step, before any observation, is not counted).
All measures are in [0, 1]; higher is better.

convergence   (N - k) / N, where k is the observation from which the true goal is
              ranked first until the end; 0 if it is not ranked first at the end.
              2016 paper example: N = 10, converging at observation 6 gives 0.4.
auc           1 - sum(ranks) / (|G| * N): 1 minus the area under the rank curve
              relative to always ranking the true goal last. The paper does not
              specify plain sum vs. trapezoid; plain sum is used here.
ranked_first  fraction of observations at which the true goal is ranked first.
"""

from __future__ import annotations


def convergence(ranks: list[int]) -> float:
    n = len(ranks)
    if n == 0 or ranks[-1] != 1:
        return 0.0
    k = n
    while k > 1 and ranks[k - 2] == 1:
        k -= 1
    return (n - k) / n


def auc(ranks: list[int], n_goals: int) -> float:
    if not ranks:
        return 0.0
    return 1.0 - sum(ranks) / (n_goals * len(ranks))


def ranked_first(ranks: list[int]) -> float:
    return sum(1 for r in ranks if r == 1) / len(ranks) if ranks else 0.0


def all_measures(ranks: list[int], n_goals: int) -> dict:
    return {
        "convergence": convergence(ranks),
        "auc": auc(ranks, n_goals),
        "ranked_first": ranked_first(ranks),
    }
