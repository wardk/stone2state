"""Measure the work required to compute all current shore dry fractions.

Uses an existing regional parent export, without generating the full world or
changing any physical or food rule.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from backend.parent_export import parent_from_export
from backend.tile_interior import SHORE, _shore_water, generate_tile, tile_mode
from backend.tile_parent_contract import TILE_LAKE, TILE_OCEAN
from backend.tile_refinement import TileParent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--full-tile-sample", type=int, default=100)
    args = parser.parse_args()
    started = perf_counter()
    data = json.loads(args.parent.read_text(encoding="utf-8"))
    tiles = TileParent.from_parent(parent_from_export(data))
    setup_seconds = perf_counter() - started
    kinds = tiles.contract.tile_kind
    land = (kinds != TILE_OCEAN) & (kinds != TILE_LAKE)
    rx, ry = tiles.receiver_x, tiles.receiver_y
    valid = (rx >= 0) & (ry >= 0)
    target = kinds[np.clip(ry, 0, tiles.height - 1), np.mod(rx, tiles.width)]
    possible = land & valid & ((target == TILE_OCEAN) | (target == TILE_LAKE))
    candidates = np.argwhere(possible)
    interface_seconds = 0.0
    mask_seconds = 0.0
    shores = []
    for y, x in candidates:
        x, y = int(x), int(y)
        start = perf_counter()
        interface = tiles.tile_interface(x, y)
        mode, _, sides = tile_mode(tiles, interface)
        interface_seconds += perf_counter() - start
        if mode != SHORE:
            continue
        start = perf_counter()
        mask = _shore_water(tiles, interface, sides, tiles.tile_size)
        mask_seconds += perf_counter() - start
        shores.append((x, y, int(np.count_nonzero(~mask))))
    full_tile_seconds = 0.0
    full_sample = shores[:max(0, args.full_tile_sample)]
    for x, y, expected_dry in full_sample:
        start = perf_counter()
        tile = generate_tile(tiles, x, y)
        full_tile_seconds += perf_counter() - start
        if int(np.count_nonzero(~tile.is_water)) != expected_dry:
            raise AssertionError(f"mask and full tile disagree at {(x, y)}")
    probe = next((dry for x, y, dry in shores if (x, y) == (387, 206)), None)
    print(json.dumps({
        "parent_seed": data["seed"], "generator_version": data["generator_version"],
        "setup_seconds": setup_seconds,
        "land_parents": int(np.count_nonzero(land)),
        "possible_mouths": int(len(candidates)),
        "shore_tiles": len(shores),
        "shore_interface_seconds": interface_seconds,
        "shore_mask_seconds": mask_seconds,
        "full_tile_sample": len(full_sample),
        "full_tile_sample_seconds": full_tile_seconds,
        "probe_387_206_dry_cells": probe,
    }, indent=2))


if __name__ == "__main__":
    main()
