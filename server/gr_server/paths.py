from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS_DIR = REPO_ROOT / "experiments"
SCENES_DIR = REPO_ROOT / "scenes"
# Downloaded, non-redistributable assets (git-ignored).
ASSETS_DIR = REPO_ROOT / "server" / "assets"
