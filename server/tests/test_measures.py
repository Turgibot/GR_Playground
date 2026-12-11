from gr_server.engine.measures import all_measures, convergence, ranked_first


def test_paper_example_goal_mirroring():
    # 2016 paper, Figure 1(b): goal mirroring converges at observation 6 of 10 -> 40%,
    # and ranks the correct goal first 5 times.
    ranks = [3, 2, 2, 2, 2, 1, 1, 1, 1, 1]
    assert convergence(ranks) == 0.4
    assert ranked_first(ranks) == 0.5


def test_paper_example_human():
    # Same figure: the human converges at observation 5 -> 50%, ranked first 6 times.
    ranks = [4, 4, 4, 4, 1, 1, 1, 1, 1, 1]
    assert convergence(ranks) == 0.5
    assert ranked_first(ranks) == 0.6


def test_no_convergence_and_bounds():
    m = all_measures([1, 1, 2], n_goals=6)
    assert m["convergence"] == 0.0
    assert 0 < m["auc"] < 1
    assert all_measures([6, 6], n_goals=6)["auc"] == 0.0
