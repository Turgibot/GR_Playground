"""Snapshot the API into JSON files for a static build of the web app.

`/api/experiments/2016_mor` is written to `<out>/experiments/2016_mor.json`,
which is where the web app's static data source looks for it.

Usage: uv run python -m gr_server.export_static [out_dir]
Default out_dir: web/public/data
"""

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from .app import REPO_ROOT, app, static_routes


def export(out_dir: Path) -> int:
    client = TestClient(app)
    for route in static_routes():
        resp = client.get(route)
        resp.raise_for_status()
        target = out_dir / (route.removeprefix("/api/") + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(resp.json(), indent=2, ensure_ascii=False), encoding="utf-8")
    return len(static_routes())


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / "web" / "public" / "data"
    n = export(out)
    print(f"Wrote {n} files to {out}")
