"""Build and check every shared tile record on the parent grid (plan phase 1).

Run ``python -m tools.scan_tile_skeleton`` after a world export. It reads
``output/regional_parent.json`` and writes ``output/tile_skeleton_scan.json``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

from backend.parent_export import parent_from_export
from backend.tile_refinement import TileParent, scan_tile_skeleton


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--output", type=Path, default=Path("output/tile_skeleton_scan.json"))
    args = parser.parse_args()
    data = json.loads(args.parent.read_text(encoding="utf-8"))
    started = perf_counter()
    tiles = TileParent.from_parent(parent_from_export(data))
    prepared = perf_counter()
    report = scan_tile_skeleton(tiles)
    report["seconds"] = {"prepare_parent": round(prepared - started, 2),
                         "scan": round(perf_counter() - prepared, 2)}
    report["parent"] = {"seed": data["seed"], "generator_version": data["generator_version"]}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
