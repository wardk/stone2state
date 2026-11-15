"""Parent-scale dry area implied by the lazy 1 km shore geometry.

Only shore masks are evaluated. No tile terrain, drainage, soil, or vegetation
is generated, and the masks are discarded after their dry-cell counts are
recorded. Ocean and lake parents have zero dry area; neighbouring land
parents carry shore water regardless of their drainage destination. A land
tile diagonally touching one water parent also gets a small corner mask.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from .tile_interior import (RULE_VERSION as INTERIOR_RULE_VERSION, UnsupportedTile,
                            shore_geometry, tile_mode)
from .tile_parent_contract import TILE_LAKE, TILE_OCEAN
from .tile_refinement import TileParent


RULE_VERSION = f"shore-land-fraction-1:{INTERIOR_RULE_VERSION}"


def derive_shore_dry_land_fraction(config, topology, elevation, hydrology) -> tuple[np.ndarray, int, bool]:
    """Return dry share, shore count, and whether 1 km shore rules apply."""
    size = round(topology.cell_width_km)
    if (abs(topology.cell_width_km - size) > 1e-9 or size < 2
            or abs(topology.cell_height_km - topology.cell_width_km) > 1e-9):
        # The tile engine itself cannot refine this grid. Keep the existing
        # categorical land convention for non-square test and custom worlds.
        from .surface_classes import SURFACE_LAND
        return (np.asarray(hydrology.surface_class_code) == SURFACE_LAND).astype(float), 0, False
    # The shore mask needs the drainage graph and water levels, but not the
    # seasonal volumes that full tile generation carries along its links.
    shore_hydrology = SimpleNamespace(
        surface_class_code=hydrology.surface_class_code,
        downstream_x=hydrology.downstream_x,
        downstream_y=hydrology.downstream_y,
        lake_id=hydrology.lake_id,
        filled_elevation_m=hydrology.filled_elevation_m,
    )
    parent = SimpleNamespace(config=config, topology=topology,
                             elevation=elevation, hydrology=shore_hydrology)
    tiles = TileParent.from_parent(parent)
    kinds = tiles.contract.tile_kind
    land = (kinds != TILE_OCEAN) & (kinds != TILE_LAKE)
    fraction = land.astype(float)

    water = ~land
    candidate = land & (np.roll(water, 1, axis=1) | np.roll(water, -1, axis=1))
    candidate[1:] |= land[1:] & water[:-1]
    candidate[:-1] |= land[:-1] & water[1:]
    north = np.roll(water, 1, axis=0)
    south = np.roll(water, -1, axis=0)
    north[0] = False
    south[-1] = False
    for diagonal in (north, south):
        candidate |= land & (np.roll(diagonal, 1, axis=1)
                             | np.roll(diagonal, -1, axis=1))
    shore_count = 0
    for y, x in np.argwhere(candidate):
        x, y = int(x), int(y)
        interface = tiles.tile_interface(x, y)
        try:
            mode, body, _ = tile_mode(tiles, interface)
        except UnsupportedTile:
            continue
        mask, _, _, _, _ = shore_geometry(
            tiles, interface, body if mode == "shore" else None)
        if not mask.any():
            continue
        fraction[y, x] = np.count_nonzero(~mask) / mask.size
        shore_count += 1
    return fraction, shore_count, True
