"""Assemble the static Sites bundle from canonical source and atlas output."""

from __future__ import annotations

import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ATLAS = ROOT.parent / "output" / "model_atlas.json"
DIST = ROOT / "dist"


def main() -> None:
    if not ATLAS.exists():
        raise SystemExit("Missing output/model_atlas.json; run python -m backend.export_model_atlas first")
    DIST.mkdir(exist_ok=True)
    for name in ("index.html", "style.css", "app.js", "model_atlas.js"):
        shutil.copy2(ROOT / name, DIST / name)
    shutil.copy2(ATLAS, DIST / "model_atlas.json")
    print(f"Built {DIST}")


if __name__ == "__main__":
    main()
