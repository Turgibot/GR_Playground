import pytest
from fastapi.testclient import TestClient

from gr_server.app import app, static_routes
from gr_server.paths import DATASETS_DIR

client = TestClient(app)


def test_experiments_listed():
    ids = [e["id"] for e in client.get("/api/experiments").json()]
    assert {"2016_mor", "2017_mor"} <= set(ids)


def test_static_routes_never_include_live_or_scene_meshes():
    routes = static_routes()
    assert all(not r.startswith("/api/live/") for r in routes)
    assert "/api/scenes/cubicles/goalsets/2016_mor_estimated" in routes


def test_static_routes_all_respond():
    for r in static_routes():
        assert client.get(r).status_code == 200, r


@pytest.mark.skipif(not (DATASETS_DIR / "2016_mor_rrtstar" / "dataset.json").is_file(), reason="dataset not generated")
def test_problem_has_ten_observations_ending_at_goal():
    lst = client.get("/api/experiments/2016_mor/problems").json()
    assert len(lst["problems"]) == 12
    detail = client.get(f"/api/experiments/2016_mor/problems/{lst['problems'][0]['id']}").json()
    obs = detail["observations"]
    assert len(obs) == 10 and obs[-1]["pose"][:3] == pytest.approx(detail["problem"]["path"][-1][:3], abs=1e-3)


def test_unknown_problem_is_404():
    assert client.get("/api/experiments/2017_mor/problems").status_code == 404
