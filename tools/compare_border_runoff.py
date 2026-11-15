"""Compare minor-stream concentration near 25 km tile boundaries."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import backend.tile_interior as interior
from backend.parent_export import parent_from_export
from backend.tile_refinement import TileParent


REGIONS = {"willow_river": (147, 56), "heather_moor": (379, 322)}


def measure(tiles, centre):
    row, col = np.indices((tiles.tile_size, tiles.tile_size))
    border = np.minimum.reduce((row, col, tiles.tile_size-1-row, tiles.tile_size-1-col))
    counts = np.zeros(tiles.tile_size//2+1, dtype=int)
    stream_total = failures = 0
    mean_fills = []
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            tile = interior.generate_tile(tiles, centre[0]+dx, centre[1]+dy)
            stream = tile.is_stream
            stream_total += int(stream.sum())
            counts += np.bincount(border[stream], minlength=len(counts))[:len(counts)]
            failures += sum(interior.validate_tile(tiles, tile).values())
            mean_fills.append(interior.tile_quality(tile)["mean_fill_m"])
    return {"total": stream_total, "rings_0_to_5": counts[:6].tolist(),
            "within_3_km": int(counts[:4].sum()), "invariant_failures": failures,
            "mean_fill_m": round(float(np.mean(mean_fills)), 2),
            "p90_tile_mean_fill_m": round(float(np.percentile(mean_fills, 90)), 2)}


def main():
    parent = parent_from_export(json.loads(Path("output/regional_parent.json").read_text(encoding="utf-8")))
    tiles = TileParent.from_parent(parent)
    for strength in (0.0, 4.0, 6.0, 8.0):
        interior.BORDER_ROUTE_PENALTY_M = strength
        for name, centre in REGIONS.items():
            print(name, "route_penalty_m", strength, measure(tiles, centre))


if __name__ == "__main__":
    main()
