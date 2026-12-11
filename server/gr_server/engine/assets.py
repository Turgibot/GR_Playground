"""Download and verify a scene's asset files.

Scene assets come from third-party repositories pinned to a commit and checked
by SHA-256 (see `scenes/<id>/scene.json`). They are stored under
`server/assets/<scene id>/`, which is git-ignored.

Usage: uv run python -m gr_server.engine.assets [scene_id ...]   (default: all scenes)
"""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from ..paths import ASSETS_DIR, SCENES_DIR


def scene_definition(scene_id: str) -> dict:
    path = SCENES_DIR / scene_id / "scene.json"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown scene: {scene_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def asset_path(scene_id: str, role: str) -> Path:
    """Local path of a scene asset ('environment', 'robot', ...), downloading it if needed."""
    scene = scene_definition(scene_id)
    src = scene["source"]
    spec = src["files"][role]
    target = ASSETS_DIR / scene_id / Path(spec["path"]).name
    if target.is_file() and _sha256(target) == spec["sha256"]:
        return target

    url = f"https://raw.githubusercontent.com/{src['repository']}/{src['commit']}/{spec['path']}"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as resp:
        tmp.write_bytes(resp.read())
    digest = _sha256(tmp)
    if digest != spec["sha256"]:
        tmp.unlink()
        raise RuntimeError(f"Checksum mismatch for {url}: got {digest}, expected {spec['sha256']}")
    tmp.replace(target)
    return target


def fetch_scene(scene_id: str) -> list[Path]:
    roles = scene_definition(scene_id)["source"]["files"].keys()
    return [asset_path(scene_id, role) for role in roles]


if __name__ == "__main__":
    ids = sys.argv[1:] or sorted(p.name for p in SCENES_DIR.iterdir() if (p / "scene.json").is_file())
    for sid in ids:
        for p in fetch_scene(sid):
            print(f"{sid}: {p}")
