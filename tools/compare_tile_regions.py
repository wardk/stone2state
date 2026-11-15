"""Run the fixed twelve review regions on tile-local refinement (plan phase 3).

Run ``python -m tools.compare_tile_regions`` after ``tools.review_5km_water``
has written ``output/5km_water_review_selection.json``. It writes
``output/tile_region_comparison.json``. ``--coverage`` also counts the
land parents of the whole world by tile group.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from backend.parent_export import parent_from_export
from backend.tile_interior import tile_group
from backend.tile_parent_contract import TILE_LAKE, TILE_OCEAN
from backend.tile_views import TileSource


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--selection", type=Path,
                        default=Path("output/5km_water_review_selection.json"))
    parser.add_argument("--output", type=Path, default=Path("output/tile_region_comparison.json"))
    parser.add_argument("--coverage", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.parent.read_text(encoding="utf-8"))
    source = TileSource(parent_from_export(data))
    regions = []
    for item in json.loads(args.selection.read_text(encoding="utf-8"))["selection"]:
        summary = source.region_view(item["parent_x"], item["parent_y"])["validation"]
        regions.append({
            "label": item["label"], "parent": [item["parent_x"], item["parent_y"]],
            "generated": summary["generated_tiles"], "water": summary["water_tiles"],
            "pending": summary["pending_tiles"],
            "invariant_failures": summary["invariant_failures"],
            "status": ("complete" if not summary["pending_tiles"]
                       and not summary["invariant_failures"] else
                       "failed" if summary["invariant_failures"] else "partial"),
        })
    report = {"parent": {"seed": data["seed"], "generator_version": data["generator_version"]},
              "regions": regions}
    if args.coverage:
        tiles = source.tiles
        kinds = tiles.contract.tile_kind
        land = np.argwhere((kinds != TILE_OCEAN) & (kinds != TILE_LAKE))
        groups = Counter(tile_group(tiles, tiles.tile_interface(int(x), int(y))) for y, x in land)
        report["coverage"] = {"land_parents": int(len(land)), "groups": dict(sorted(groups.items()))}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for region in regions:
        print(f"{region['label']:<22} {str(region['parent']):<12} generated {region['generated']} "
              f"water {region['water']} pending {region['pending']} "
              f"failures {region['invariant_failures']}  {region['status']}")
    if args.coverage:
        print(report["coverage"])


if __name__ == "__main__":
    main()
