"""Draw connected 1 km shore regions beside their 25 km classifications.

Run after ``tools.review_food_shores``. The stitched maps draw no parent-tile
boundaries, so discontinuities and implausible shapes remain visible.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np

from backend.generation import generate_world
from backend.tile_interior import generate_tile
from backend.tile_parent_contract import TILE_LAKE, TILE_OCEAN
from backend.tile_refinement import TileParent
from tools.audit_food_refinement import _config


# Two severe ocean cases, two severe lake cases, two shores near their parent
# area, and two adjacent land parents whose shore does not retreat inward.
REVIEW = (
    ("Severe ocean: island", (387, 206)),
    ("Severe lake: inlet", (478, 303)),
    ("Severe ocean: coast", (255, 306)),
    ("Severe lake: coast", (95, 276)),
    ("Near-area ocean shore", (374, 169)),
    ("Near-area lake shore", (474, 310)),
    ("Ocean-adjacent land", (161, 283)),
    ("Lake-adjacent land", (324, 78)),
)


def _region(tiles: TileParent, cx: int, cy: int, radius: int) -> tuple[np.ndarray, np.ndarray]:
    side = 2 * radius + 1
    size = tiles.tile_size
    fine = np.zeros((side * size, side * size), dtype=np.int8)
    coarse = np.zeros((side, side), dtype=np.int8)
    for row, dy in enumerate(range(-radius, radius + 1)):
        y = cy + dy
        if not 0 <= y < tiles.height:
            raise ValueError("review region crosses the north or south world edge")
        for column, dx in enumerate(range(-radius, radius + 1)):
            x = (cx + dx) % tiles.width
            kind = int(tiles.contract.tile_kind[y, x])
            if kind == TILE_OCEAN:
                local = np.zeros((size, size), dtype=np.int8)
                coarse[row, column] = 0
            elif kind == TILE_LAKE:
                local = np.ones((size, size), dtype=np.int8)
                coarse[row, column] = 1
            else:
                tile = generate_tile(tiles, x, y)
                local = np.where(tile.is_water,
                                 1 if (tile.body_name or "").startswith("lake:") else 0,
                                 2).astype(np.int8)
                coarse[row, column] = 2
            fine[row * size:(row + 1) * size, column * size:(column + 1) * size] = local
    return fine, coarse


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("world.toml"))
    parser.add_argument("--sample", type=Path, default=Path("docs/food_shore_review_sample.json"))
    parser.add_argument("--image", type=Path, default=Path("docs/connected_shore_review.png"))
    parser.add_argument("--output", type=Path, default=Path("docs/connected_shore_review.json"))
    parser.add_argument("--radius", type=int, default=2,
                        help="parent tiles on each side of the central tile")
    args = parser.parse_args()
    if args.radius < 1:
        parser.error("--radius must be positive")
    sample = json.loads(args.sample.read_text(encoding="utf-8"))
    selected = {tuple(item["parent"]): item for item in sample["selection"]}
    missing = [address for _, address in REVIEW if address not in selected]
    if missing:
        parser.error(f"review centres missing from sample: {missing}")
    world = generate_world(config=_config(args.config))
    if world.config.seed != sample["world_seed"]:
        parser.error("config and shoreline sample use different seeds")
    tiles = TileParent.from_parent(world)
    cmap = ListedColormap(["#2e7299", "#64a4bc", "#9fb876"])
    fig, axes = plt.subplots(4, 4, figsize=(19, 20))
    report = []
    for index, (label, (cx, cy)) in enumerate(REVIEW):
        fine, coarse = _region(tiles, cx, cy, args.radius)
        parent = selected[(cx, cy)]
        row, pair = divmod(index, 2)
        local_ax = axes[row, pair * 2]
        parent_ax = axes[row, pair * 2 + 1]
        for ax, raster, title in (
            (local_ax, fine, "stitched 1 km shore"),
            (parent_ax, coarse, "25 km classification"),
        ):
            ax.imshow(raster, cmap=cmap, vmin=0, vmax=2, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.plot((raster.shape[1] - 1) / 2, (raster.shape[0] - 1) / 2,
                    marker="+", color="#b5242d", markersize=9, markeredgewidth=1.5)
            ax.set_title(title, fontsize=10)
        local_ax.set_xlabel(
            f"{label} ({cx}, {cy}) · centre dry {parent['dry_fraction']:.0%} · "
            f"parent productive {parent['parent_productive_fraction']:.0%}", fontsize=9)
        report.append({
            "label": label, "centre": [cx, cy],
            "water_body": parent["water_body"], "tile_mode": parent["tile_mode"],
            "shore_sides": parent["shore_sides"],
            "centre_dry_fraction": parent["dry_fraction"],
            "parent_productive_fraction": parent["parent_productive_fraction"],
            "region_fine_dry_fraction": float(np.mean(fine == 2)),
            "region_parent_land_fraction": float(np.mean(coarse == 2)),
            "region_parent_ocean_count": int(np.sum(coarse == 0)),
            "region_parent_lake_count": int(np.sum(coarse == 1)),
        })
    fig.suptitle("Connected shores: local water and parent classification\n"
                 "Dark blue: ocean · light blue: lake · green: dry land · red +: review centre",
                 fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 0.955), h_pad=2.4, w_pad=1.2)
    args.image.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.image, dpi=145)
    plt.close(fig)
    output = {"seed": world.config.seed, "radius_parent_tiles": args.radius,
              "tile_size_km": tiles.tile_size, "regions": report}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({"regions": len(report), "image": str(args.image),
                      "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
