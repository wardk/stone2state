"""Select and draw shoreline cases before changing overworld food land area.

Run after ``tools.audit_food_refinement``. The existing audit fixes the
candidate pool; this tool regenerates the same world to draw its 1 km water
masks and label ocean versus lake contacts.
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
from backend.tile_refinement import TileParent
from tools.audit_food_refinement import _config


GROUPS = (
    ("Severe output gap", lambda r: r["dry_ha"] < 62500 and
     r["large_ceiling_shortfall"] and r["land_area_pressure_fraction"] > 0.20,
     lambda r: max(v["ceiling_shortfall_fraction"] for v in r["modes"].values())),
    ("Moderate area pressure", lambda r: r["dry_ha"] < 62500 and
     0.05 < r["land_area_pressure_fraction"] <= 0.20,
     lambda r: -abs(r["land_area_pressure_fraction"] - 0.12)),
    ("Near parent area", lambda r: r["dry_ha"] < 62500 and
     r["land_area_pressure_fraction"] <= 0.05,
     lambda r: r["dry_ha"] / 62500),
    ("Water-adjacent, no retreat", lambda r: r["dry_ha"] == 62500 and
     r["selection_reason"] in ("coast_or_lakeshore", "productive_shore"),
     lambda r: r["parent_productive_ha"] / 62500),
)


def _body(tiles: TileParent, tile, x: int, y: int) -> str:
    if tile.body_name:
        return "lake" if tile.body_name.startswith("lake:") else "ocean"
    bodies = set()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == dy == 0 or not 0 <= y + dy < tiles.height:
                continue
            body = tiles.water_body(((x + dx) % tiles.width, y + dy))
            if body:
                bodies.add("lake" if body[0].startswith("lake:") else "ocean")
    return "+".join(sorted(bodies)) if bodies else "none"


def _distance(a: dict, b: dict, width: int) -> float:
    dx = abs(a["parent"][0] - b["parent"][0])
    dx = min(dx, width - dx)
    dy = abs(a["parent"][1] - b["parent"][1])
    return float(np.hypot(dx, dy))


def _choose(candidates: list[dict], count: int, width: int) -> list[dict]:
    """Include both body types, then spread the rest across the world."""
    if not candidates:
        return []
    selected: list[dict] = []
    selected_ids: set[tuple[int, int]] = set()
    for body in ("ocean", "lake"):
        item = next((r for r in candidates if r["water_body"] == body), None)
        if item is not None and tuple(item["parent"]) not in selected_ids:
            selected.append(item)
            selected_ids.add(tuple(item["parent"]))
    if not selected:
        selected.append(candidates[0])
        selected_ids.add(tuple(candidates[0]["parent"]))
    while len(selected) < min(count, len(candidates)):
        remaining = [r for r in candidates if tuple(r["parent"]) not in selected_ids]
        item = max(remaining, key=lambda r: (min(_distance(r, s, width) for s in selected),
                                            r["selection_score"]))
        selected.append(item)
        selected_ids.add(tuple(item["parent"]))
    return selected[:count]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("world.toml"))
    parser.add_argument("--audit", type=Path, default=Path("output/food_refinement_audit.json"))
    parser.add_argument("--output", type=Path, default=Path("docs/food_shore_review_sample.json"))
    parser.add_argument("--image", type=Path, default=Path("docs/food_shore_review.png"))
    parser.add_argument("--per-group", type=int, default=6)
    args = parser.parse_args()
    if args.per_group < 1:
        parser.error("--per-group must be positive")
    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    world = generate_world(config=_config(args.config))
    if (audit["world"]["seed"] != world.config.seed or
            audit["world"]["grid"] != [world.config.grid_width, world.config.grid_height]):
        parser.error("audit and config refer to different worlds")
    tiles = TileParent.from_parent(world)
    records = []
    for row in audit["tiles"]:
        if row["status"] != "generated":
            continue
        x, y = row["parent"]
        tile = generate_tile(tiles, x, y)
        actual_dry_ha = int(np.count_nonzero(~tile.is_water) * 100)
        if actual_dry_ha != row["dry_ha"]:
            raise ValueError(f"tile {(x, y)} differs from audit; regenerate the audit")
        records.append({**row, "water_body": _body(tiles, tile, x, y),
                        "tile_mode": tile.mode, "shore_sides": list(tile.shore_sides),
                        "water_mask": tile.is_water})
    selected = []
    sizes = {}
    for label, predicate, score in GROUPS:
        candidates = [r for r in records if predicate(r)]
        for row in candidates:
            row["selection_score"] = float(score(row))
        candidates.sort(key=lambda r: r["selection_score"], reverse=True)
        sizes[label] = len(candidates)
        for row in _choose(candidates, args.per_group, tiles.width):
            selected.append((label, row))

    fig, axes = plt.subplots(len(GROUPS), args.per_group, figsize=(3.05 * args.per_group, 3.65 * len(GROUPS)))
    axes = np.asarray(axes).reshape(len(GROUPS), args.per_group)
    cmap = ListedColormap(["#367fa5", "#a4b77a"])
    for i, (label, _, _) in enumerate(GROUPS):
        entries = [r for group, r in selected if group == label]
        for j, ax in enumerate(axes[i]):
            ax.set_xticks([])
            ax.set_yticks([])
            if j >= len(entries):
                ax.axis("off")
                continue
            row = entries[j]
            ax.imshow((~row["water_mask"]).astype(int), cmap=cmap, vmin=0, vmax=1,
                      interpolation="nearest")
            gap = max(v["ceiling_shortfall_fraction"] for v in row["modes"].values())
            x, y = row["parent"]
            ax.set_title(f"({x}, {y})  {row['water_body']}\ndry {row['dry_ha']/62500:.0%}  "
                         f"area gap {row['land_area_pressure_fraction']:.0%}\n"
                         f"max yield gap {gap:.0%}", fontsize=8)
        axes[i, 0].set_ylabel(label, rotation=90, fontsize=10, labelpad=8)
    fig.suptitle("Food opportunity at refined shores — blue: open water, green: dry land", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    args.image.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.image, dpi=170)
    plt.close(fig)
    output = {
        "world_seed": world.config.seed,
        "audit": str(args.audit),
        "candidate_counts": sizes,
        "selection": [
            {"group": label, "parent": row["parent"], "water_body": row["water_body"],
             "tile_mode": row["tile_mode"], "shore_sides": row["shore_sides"],
             "dry_fraction": row["dry_ha"] / 62500,
             "parent_productive_fraction": row["parent_productive_ha"] / 62500,
             "land_area_pressure_fraction": row["land_area_pressure_fraction"],
             "maximum_mode_yield_gap_fraction": max(v["ceiling_shortfall_fraction"]
                                                   for v in row["modes"].values()),
             "selection_reason": row["selection_reason"]}
            for label, row in selected
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({"candidate_counts": sizes, "selected": len(selected),
                      "image": str(args.image), "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
