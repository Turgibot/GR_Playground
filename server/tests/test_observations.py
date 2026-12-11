import numpy as np
import pytest

from gr_server.engine.observations import pose_at, sample

PATH = np.array([
    [0, 0, 0, 0, 0, 0, 1],
    [10, 0, 0, 0, 0, 0, 1],
    [10, 30, 0, 0, 0, 0.7071068, 0.7071068],
])


def test_even_spacing_ends_at_goal_and_is_uniform():
    obs = sample(PATH, "even:4")
    assert [o["index"] for o in obs] == [1, 2, 3, 4]
    assert [o["s"] for o in obs] == [10, 20, 30, 40]
    np.testing.assert_allclose(obs[-1]["pose"][:3], [10, 30, 0])
    np.testing.assert_allclose(obs[0]["pose"][:3], [10, 0, 0])


def test_waypoints_skip_the_start():
    obs = sample(PATH, "waypoints")
    assert len(obs) == 2
    np.testing.assert_allclose(obs[0]["pose"][:3], [10, 0, 0])


def test_spacing_uses_bounds_diagonal():
    obs = sample(PATH, "spacing:0.01", bounds_diagonal=1000)  # step 10 -> 4 points over length 40
    assert len(obs) == 4


def test_rotation_is_interpolated_and_unit():
    p = pose_at(PATH, 25.0)  # halfway along the second segment
    np.testing.assert_allclose(p[:3], [10, 15, 0])
    assert np.isclose(np.linalg.norm(p[3:]), 1.0)
    assert 0 < p[5] < 0.7071068


def test_unknown_method():
    with pytest.raises(ValueError):
        sample(PATH, "nope")
