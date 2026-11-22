"""Views over tile-local refinement for the server and viewers (plan phase 3).

``TileSource`` generates tiles on demand and keeps a small disposable cache.
Three views are built from it:

* ``tile_payload``: one 1 km tile as compact arrays;
* ``local_view``: a 15 x 15 window of 1 km cells around a 5 km cell;
* ``region_view``: a 3 x 3 parent block as 15 x 15 cells of 5 km, each
  aggregated from a 5 x 5 block of 1 km cells.

The local window feeds the inspector; the 5 km aggregate remains available to
other callers. The 5 km view is derived from the 1 km tiles; nothing is simulated at
5 km. Ocean and lake tiles are entirely water. A land tile sharing an edge
or corner with either body carries its local shore independently of drainage.

See ``docs/tile_local_refinement_plan.md``.
"""
from __future__ import annotations

from collections import OrderedDict

import numpy as np

from .tile_interior import (
    RULE_VERSION as INTERIOR_RULE_VERSION, Tile, UnsupportedTile, generate_tile, validate_tile,
)
from .tile_parent_contract import CONTRACT_VERSION, TILE_KIND_NAMES, TILE_LAKE, TILE_OCEAN
from .tile_refinement import RULE_VERSION as SKELETON_RULE_VERSION, TileParent
from .tile_soil import (
    RULE_VERSION as SOIL_RULE_VERSION, PARENT_MATERIAL_NAMES, SOIL_CLASS_NAMES,
    generate_soil_tile, has_soil_inputs,
)
from .tile_vegetation import (
    RULE_VERSION as VEGETATION_RULE_VERSION, BIOME_NAMES,
    generate_vegetation_tile, has_vegetation_inputs,
)

VIEW_VERSION = "tile-views-6"
WINDOW = 15
BLOCK = 5
MOSAIC_LAYERS = ("landscape", "terrain", "water", "material", "soil_class", "soil_depth",
                 "texture", "nutrients", "waterlogging", "salinity", "biome",
                 "productivity", "tree_cover")
GENERATED, WATER, PENDING = "generated", "water", "pending"
# A land parent with no receiver has no interior yet (none exist in the
# seed-54321 world; they would be closed basins without a spill).
PENDING_KIND = "no_outlet_tile"


def _rounded(value, digits: int = 2):
    return None if value is None or not np.isfinite(value) else round(float(value), digits)


class TileSource:
    """Generates tiles lazily; the cache only saves time and can be dropped."""

    def __init__(self, parent, cache_size: int = 64) -> None:
        self.parent = parent
        self.tiles = TileParent.from_parent(parent)
        self.has_soil = has_soil_inputs(parent)
        self.has_vegetation = self.has_soil and has_vegetation_inputs(parent)
        self.cache_size = cache_size
        self._cache: OrderedDict[tuple[int, int], dict] = OrderedDict()

    @property
    def versions(self) -> dict:
        return {"parent_contract": CONTRACT_VERSION, "skeleton": SKELETON_RULE_VERSION,
                "interior": INTERIOR_RULE_VERSION, "soil": SOIL_RULE_VERSION if self.has_soil else None,
                "vegetation": VEGETATION_RULE_VERSION if self.has_vegetation else None,
                "views": VIEW_VERSION}

    def record(self, x: int, y: int) -> dict:
        """Status, kind, and (when generated) the tile for parent ``(x, y)``."""
        x %= self.tiles.width
        if not 0 <= y < self.tiles.height:
            raise ValueError("tile row outside the world")
        cached = self._cache.get((x, y))
        if cached is not None:
            self._cache.move_to_end((x, y))
            return cached
        kind = int(self.tiles.contract.tile_kind[y, x])
        record = {"parent": (x, y), "kind": TILE_KIND_NAMES[kind], "tile": None,
                  "level_m": None, "failures": 0}
        if kind in (TILE_OCEAN, TILE_LAKE):
            record["status"] = WATER
            record["level_m"] = float(self.tiles.contract.water_level_m[y, x])
        else:
            try:
                tile = generate_tile(self.tiles, x, y)
            except UnsupportedTile:
                record["status"] = PENDING
            else:
                record["status"] = GENERATED
                record["tile"] = tile
                if self.has_soil:
                    record["soil"] = generate_soil_tile(self.parent, tile)
                if self.has_vegetation:
                    record["vegetation"] = generate_vegetation_tile(self.parent, tile, record["soil"])
                record["checks"] = validate_tile(self.tiles, tile)
                record["failures"] = int(sum(record["checks"].values()))
        self._cache[(x, y)] = record
        if len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)
        return record

    def mosaic_view(self, x: int, y: int, layer: str) -> dict:
        """A 125 km square of 1 km values for one selected map layer."""
        if layer not in MOSAIC_LAYERS:
            raise ValueError("unknown regional layer")
        if not 2 <= y < self.tiles.height - 2:
            raise ValueError("regional centre must leave two parent rows on each side")
        x %= self.tiles.width
        tile_size = self.tiles.tile_size
        width = 5 * tile_size
        water = np.zeros((width, width), dtype=np.uint8)
        streams = np.zeros((width, width), dtype=np.uint8)
        discharge = np.zeros((width, width), dtype=float)
        downstream = np.full((width, width), -1, dtype=np.int32)
        inlet_water = np.full((width, width), -1, dtype=np.int32)
        values = np.full((width, width), np.nan)
        elevation = np.full((width, width), np.nan) if layer == "landscape" else None
        tree_cover = np.full((width, width), np.nan) if layer == "landscape" else None
        pending = []
        parent_columns = {(x + column - 2) % self.tiles.width: column
                          for column in range(5)}
        for row in range(5):
            for column in range(5):
                parent_x = (x + column - 2) % self.tiles.width
                parent_y = y + row - 2
                record = self.record(parent_x, parent_y)
                area = np.s_[row * tile_size:(row + 1) * tile_size,
                             column * tile_size:(column + 1) * tile_size]
                if record["status"] == WATER:
                    water[area] = 1 if record["kind"] == "ocean" else 2
                    continue
                if record["status"] != GENERATED or record["failures"]:
                    water[area] = 3
                    pending.append([parent_x, parent_y])
                    continue
                tile = record["tile"]
                water[area] = tile.water_kind_code
                streams[area] = tile.is_stream & ~tile.is_water
                for contact, water_cell in zip(tile.inlet_cells, tile.inlet_water_cells):
                    if water_cell is None or not streams[row * tile_size + contact[1],
                                                         column * tile_size + contact[0]]:
                        continue
                    inlet_water[row * tile_size + contact[1],
                                column * tile_size + contact[0]] = (
                                    (row * tile_size + water_cell[1]) * width
                                    + column * tile_size + water_cell[0])
                if tile.discharge_m3_s is not None:
                    discharge[area] = np.where(streams[area], tile.discharge_m3_s, 0.0)
                local_receiver = tile.receiver.ravel()
                for cell in np.flatnonzero(streams[area].ravel()):
                    target = int(local_receiver[cell])
                    if target >= 0:
                        target_x = column * tile_size + target % tile_size
                        target_y = row * tile_size + target // tile_size
                    else:
                        link = tile.interface.outlet
                        if (link.source_cell != (int(cell % tile_size), int(cell // tile_size))
                                or link.receiver_cell is None
                                or link.receiver[0] not in parent_columns):
                            continue
                        target_x = parent_columns[link.receiver[0]] * tile_size + link.receiver_cell[0]
                        target_y = (link.receiver[1] - (y - 2)) * tile_size + link.receiver_cell[1]
                        if not (0 <= target_y < width):
                            continue
                    downstream[row * tile_size + cell // tile_size,
                               column * tile_size + cell % tile_size] = target_y * width + target_x
                if layer == "landscape":
                    vegetation = record.get("vegetation")
                    field = None if vegetation is None else vegetation.biome_code
                    elevation[area] = np.where(tile.is_water, np.nan, tile.surface_m)
                    if vegetation is not None:
                        tree_cover[area] = np.where(tile.is_water, np.nan,
                                                    vegetation.tree_cover_fraction)
                elif layer == "terrain":
                    field = tile.surface_m
                elif layer == "water":
                    field = tile.discharge_m3_s
                elif layer in ("biome", "productivity", "tree_cover"):
                    vegetation = record.get("vegetation")
                    field = None if vegetation is None else {
                        "biome": vegetation.biome_code,
                        "productivity": vegetation.potential_productivity_kg_m2_year,
                        "tree_cover": vegetation.tree_cover_fraction,
                    }[layer]
                else:
                    soil = record.get("soil")
                    if soil is None:
                        field = None
                    elif layer == "texture":
                        field = np.select((soil.sand_fraction >= .55,
                                           soil.clay_fraction >= .38,
                                           soil.silt_fraction >= .52),
                                          (0, 2, 1), default=3)
                    else:
                        field = getattr(soil, {
                            "material": "parent_material_code",
                            "soil_class": "soil_class_code",
                            "soil_depth": "depth_m",
                            "nutrients": "mineral_nutrient_supply",
                            "waterlogging": "waterlogging_fraction",
                            "salinity": "salinity",
                        }[layer])
                if field is not None:
                    values[area] = np.where(tile.is_water, np.nan, field)
        result = {"kind": "mosaic", "centre_parent": [x, y], "origin_parent":
                [(x - 2) % self.tiles.width, y - 2], "width": width,
                "cell_km": 1, "layer": layer, "water": water.ravel().tolist(),
                "streams": streams.ravel().tolist(),
                "discharge": np.round(discharge.ravel(), 4).tolist(),
                "downstream": downstream.ravel().tolist(),
                "inlet_water": inlet_water.ravel().tolist(),
                "values": [None if not np.isfinite(value) else round(float(value), 4)
                           for value in values.ravel()], "pending": pending,
                "names": ({"material": PARENT_MATERIAL_NAMES,
                           "soil_class": SOIL_CLASS_NAMES,
                           "biome": BIOME_NAMES, "landscape": BIOME_NAMES,
                           "texture": ["Sandy", "Silty", "Clayey", "Mixed"]}.get(layer))}
        if layer == "landscape":
            result["elevation_m"] = [None if not np.isfinite(value) else round(float(value), 1)
                                     for value in elevation.ravel()]
            result["tree_cover"] = [None if not np.isfinite(value) else round(float(value), 3)
                                    for value in tree_cover.ravel()]
        return result

    # -- one tile -----------------------------------------------------------

    def tile_payload(self, x: int, y: int) -> dict:
        record = self.record(x, y)
        x, y = record["parent"]
        size = self.tiles.tile_size
        payload = {
            "kind": "tile", "versions": self.versions, "world_seed": self.tiles.seed,
            "parent": [x, y], "tile_kind": record["kind"], "status": record["status"],
            "size": size, "cell_km": 1, "origin_km": [x * size, y * size],
            "water_level_m": _rounded(record["level_m"]),
        }
        tile: Tile | None = record["tile"]
        if tile is None:
            return payload

        def link(item):
            return {"source": list(item.source), "receiver": list(item.receiver),
                    "kind": item.kind, "level_m": _rounded(item.level_m, 3),
                    "diagonal": item.diagonal,
                    "source_cell": list(item.source_cell) if item.source_cell else None,
                    "receiver_cell": list(item.receiver_cell) if item.receiver_cell else None,
                    "seasonal_volume_m3": list(item.seasonal_volume_m3)
                    if item.seasonal_volume_m3 else None}

        payload.update({
            "surface_m": [_rounded(value) for value in tile.surface_m.ravel()],
            "trunk_water_level_m": [_rounded(value) for value in tile.water_level_m.ravel()],
            "receiver": [int(value) for value in tile.receiver.ravel()],
            "is_trunk": [int(value) for value in tile.is_trunk.ravel()],
            "is_stream": [int(value) for value in tile.is_stream.ravel()],
            "discharge_m3_s": ([_rounded(value, 4) for value in tile.discharge_m3_s.ravel()]
                               if tile.discharge_m3_s is not None else None),
            "outlet_cell": list(tile.outlet_cell) if tile.outlet_cell else None,
            "mode": tile.mode, "body": tile.body_name,
            "body_level_m": _rounded(tile.body_level_m),
            "is_water": [int(value) for value in tile.is_water.ravel()],
            "water_kind_code": [int(value) for value in tile.water_kind_code.ravel()],
            "outlet": link(tile.interface.outlet),
            "inlets": [link(item) for item in tile.interface.inlets],
            "inlet_cells": [list(cell) for cell in tile.inlet_cells],
            "inlet_water_cells": [list(cell) if cell is not None else None
                                  for cell in tile.inlet_water_cells],
            "checks": record["checks"],
        })
        if self.has_soil:
            soil = record["soil"]
            payload["soil"] = {
                "parent_material_names": PARENT_MATERIAL_NAMES,
                "soil_class_names": SOIL_CLASS_NAMES,
                **{name: ([int(value) for value in values.ravel()]
                          if name.endswith("_code") else [_rounded(value, 4) for value in values.ravel()])
                   for name, values in vars(soil).items()},
            }
        if self.has_vegetation:
            vegetation = record["vegetation"]
            payload["vegetation"] = {
                "biome_names": BIOME_NAMES,
                **{name: ([int(value) for value in values.ravel()]
                          if name == "biome_code" else [_rounded(value, 4) for value in values.ravel()])
                   for name, values in vars(vegetation).items() if isinstance(values, np.ndarray)},
            }
        return payload

    # -- windows ------------------------------------------------------------

    def _summary(self, records) -> dict:
        unique = {record["parent"]: record for record in records}
        tiles = [{"parent": list(parent), "kind": record["kind"], "status": record["status"],
                  "failures": record["failures"]} for parent, record in sorted(unique.items())]
        return {
            "source": "tile", "versions": self.versions, "tiles": tiles,
            "generated_tiles": sum(item["status"] == GENERATED for item in tiles),
            "water_tiles": sum(item["status"] == WATER for item in tiles),
            "pending_tiles": sum(item["status"] == PENDING for item in tiles),
            "invariant_failures": sum(item["failures"] for item in tiles),
        }

    def _local_cell(self, record: dict, column: int, row: int) -> dict:
        size = self.tiles.tile_size
        x, y = record["parent"]
        cell = {"x": x * size + column, "y": y * size + row, "parent_x": x, "parent_y": y,
                "tile_status": record["status"], "terrain_elevation_m": None,
                "water_surface_elevation_m": None, "planned_river_channel": False,
                "discharge_m3_s": None, "downstream_1km": None,
                "inlet_water_1km": None}
        if record["status"] == WATER:
            cell["water_kind"] = record["kind"]
            cell["water_surface_elevation_m"] = _rounded(record["level_m"])
            return cell
        if record["status"] == PENDING:
            cell["water_kind"] = PENDING_KIND
            return cell
        tile: Tile = record["tile"]
        if tile.is_water[row, column]:
            cell["terrain_elevation_m"] = _rounded(tile.surface_m[row, column])
            cell["water_kind"] = "ocean" if tile.water_kind_code[row, column] == 1 else "lake"
            cell["water_surface_elevation_m"] = _rounded(tile.water_level_m[row, column])
            return cell
        stream = bool(tile.is_stream[row, column])
        trunk = bool(tile.is_trunk[row, column])
        cell["terrain_elevation_m"] = _rounded(tile.surface_m[row, column])
        cell["water_kind"] = "river" if stream and trunk else "tributary" if stream else "dry_land"
        if trunk:
            cell["water_surface_elevation_m"] = _rounded(tile.water_level_m[row, column])
        cell["planned_river_channel"] = stream and trunk
        if tile.discharge_m3_s is not None:
            cell["discharge_m3_s"] = _rounded(tile.discharge_m3_s[row, column], 4)
        if stream:
            for contact, water_cell in zip(tile.inlet_cells, tile.inlet_water_cells):
                if contact == (column, row) and water_cell is not None:
                    cell["inlet_water_1km"] = [x * size + water_cell[0],
                                               y * size + water_cell[1]]
            following = int(tile.receiver[row, column])
            if following >= 0:
                cell["downstream_1km"] = [x * size + following % size,
                                          y * size + following // size]
            elif tile.mode == "portal" and tile.outlet_cell == (column, row):
                link = tile.interface.outlet
                if link.receiver_cell is not None:
                    cell["downstream_1km"] = [
                        (link.receiver[0] * size + link.receiver_cell[0]) % (self.tiles.width * size),
                        link.receiver[1] * size + link.receiver_cell[1],
                    ]
        if self.has_soil:
            soil = record["soil"]
            cell["soil"] = {
                "parent_material": PARENT_MATERIAL_NAMES[int(soil.parent_material_code[row, column])],
                "soil_class": SOIL_CLASS_NAMES[int(soil.soil_class_code[row, column])],
                "depth_m": _rounded(soil.depth_m[row, column], 3),
                "sand_fraction": _rounded(soil.sand_fraction[row, column], 4),
                "silt_fraction": _rounded(soil.silt_fraction[row, column], 4),
                "clay_fraction": _rounded(soil.clay_fraction[row, column], 4),
                "coarse_fragment_fraction": _rounded(soil.coarse_fragment_fraction[row, column], 4),
                "ph": _rounded(soil.ph[row, column], 3),
                "mineral_nutrient_supply": _rounded(soil.mineral_nutrient_supply[row, column], 4),
                "permeability_mm_h": _rounded(soil.permeability_mm_h[row, column], 2),
                "available_water_capacity_mm": _rounded(soil.available_water_capacity_mm[row, column], 1),
                "waterlogging_fraction": _rounded(soil.waterlogging_fraction[row, column], 4),
                "salinity": _rounded(soil.salinity[row, column], 4),
            }
        if self.has_vegetation:
            vegetation = record["vegetation"]
            cell["vegetation"] = {
                "biome": BIOME_NAMES[int(vegetation.biome_code[row, column])],
                "potential_productivity_kg_m2_year": _rounded(vegetation.potential_productivity_kg_m2_year[row, column], 3),
                "tree_cover_fraction": _rounded(vegetation.tree_cover_fraction[row, column], 4),
                "shrub_cover_fraction": _rounded(vegetation.shrub_cover_fraction[row, column], 4),
                "grass_cover_fraction": _rounded(vegetation.grass_cover_fraction[row, column], 4),
                "bare_ground_fraction": _rounded(vegetation.bare_ground_fraction[row, column], 4),
                "moisture_availability": _rounded(vegetation.moisture_availability[row, column], 4),
            }
        return cell

    def local_view(self, x: int, y: int) -> dict:
        """1 km cells of the 3 x 3 block of 5 km cells around 5 km cell ``(x, y)``."""
        size = self.tiles.tile_size
        per_parent = size // BLOCK
        width, height = self.tiles.width * per_parent, self.tiles.height * per_parent
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("selected 5 km cell is outside the world")
        origin = ((x - 1) % width, max(0, min(y - 1, height - 3)))
        left, top = origin[0] * BLOCK, origin[1] * BLOCK
        world_km = self.tiles.width * size
        records, children = [], []
        for row in range(WINDOW):
            cells = []
            for column in range(WINDOW):
                east, south = (left + column) % world_km, top + row
                record = self.record(east // size, south // size)
                records.append(record)
                cells.append(self._local_cell(record, east % size, south % size))
            children.append(cells)
        return {"kind": "tile_local_view", "child_cell_km": 1,
                "request": {"parent_x": origin[0], "parent_y": origin[1],
                            "parent_width": 3, "parent_height": 3},
                "child_width": WINDOW, "child_height": WINDOW, "children": children,
                "validation": self._summary(records)}

    def _block_cell(self, record: dict, block_column: int, block_row: int) -> dict:
        size = self.tiles.tile_size
        per_parent = size // BLOCK
        x, y = record["parent"]
        cell = {"x": x * per_parent + block_column, "y": y * per_parent + block_row,
                "parent_x": x, "parent_y": y, "tile_status": record["status"],
                "terrain_elevation_m": None, "water_surface_elevation_m": None,
                "planned_river_channel": False, "discharge_m3_s": None, "downstream_5km": None}
        if record["status"] == WATER:
            cell["water_kind"] = record["kind"]
            cell["water_surface_elevation_m"] = _rounded(record["level_m"])
            return cell
        if record["status"] == PENDING:
            cell["water_kind"] = PENDING_KIND
            return cell
        tile: Tile = record["tile"]
        rows = slice(block_row * BLOCK, (block_row + 1) * BLOCK)
        columns = slice(block_column * BLOCK, (block_column + 1) * BLOCK)
        trunk, stream = tile.is_trunk[rows, columns], tile.is_stream[rows, columns]
        open_water = tile.is_water[rows, columns]
        surface = tile.surface_m[rows, columns]
        if 2 * int(open_water.sum()) >= open_water.size:
            # Mostly open water: the block shows the body.
            codes = tile.water_kind_code[rows, columns][open_water]
            cell["water_kind"] = "ocean" if np.count_nonzero(codes == 1) >= np.count_nonzero(codes == 2) else "lake"
            cell["water_surface_elevation_m"] = _rounded(tile.water_level_m[rows, columns][open_water].mean())
            return cell
        channel = trunk & stream
        dry = ~trunk & ~open_water
        cell["terrain_elevation_m"] = _rounded(surface[dry].mean() if dry.any()
                                               else surface.mean())
        cell["water_kind"] = ("river" if channel.any() else "tributary" if stream.any()
                              else "dry_land")
        cell["planned_river_channel"] = bool(channel.any())
        if channel.any():
            cell["water_surface_elevation_m"] = _rounded(
                tile.water_level_m[rows, columns][channel].mean())
        if tile.discharge_m3_s is None:
            return cell
        flow = tile.discharge_m3_s[rows, columns]
        cell["discharge_m3_s"] = _rounded(flow.max(), 4)
        # Follow the block's largest flow until it leaves the block.
        inside_row, inside_column = np.unravel_index(int(np.argmax(flow)), flow.shape)
        current = (block_row * BLOCK + inside_row) * size + block_column * BLOCK + inside_column
        receiver = tile.receiver.ravel()
        while True:
            following = int(receiver[current])
            if following < 0 and tile.mode == "shore":
                # The flow reaches open water inside this block.
                return cell
            if following < 0:
                link = tile.interface.outlet
                target = (link.receiver[0] * per_parent + link.receiver_cell[0] // BLOCK,
                          link.receiver[1] * per_parent + link.receiver_cell[1] // BLOCK)
                break
            target_column, target_row = following % size // BLOCK, following // size // BLOCK
            if (target_column, target_row) != (block_column, block_row):
                target = (x * per_parent + target_column, y * per_parent + target_row)
                break
            current = following
        cell["downstream_5km"] = [int(target[0]), int(target[1])]
        return cell

    def region_view(self, x: int, y: int) -> dict:
        """5 km cells of the 3 x 3 parent block around parent ``(x, y)``."""
        tiles = self.tiles
        if not (0 <= x < tiles.width and 0 <= y < tiles.height):
            raise ValueError("selected parent cell is outside the world")
        origin = ((x - 1) % tiles.width, max(0, min(y - 1, tiles.height - 3)))
        per_parent = tiles.tile_size // BLOCK
        records, children = [], []
        for row in range(3 * per_parent):
            cells = []
            for column in range(3 * per_parent):
                record = self.record(origin[0] + column // per_parent,
                                     origin[1] + row // per_parent)
                records.append(record)
                cells.append(self._block_cell(record, column % per_parent, row % per_parent))
            children.append(cells)
        return {"kind": "tile_region_view", "child_cell_km": BLOCK,
                "request": {"parent_x": origin[0], "parent_y": origin[1],
                            "parent_width": 3, "parent_height": 3},
                "child_width": 3 * per_parent, "child_height": 3 * per_parent,
                "children": children, "validation": self._summary(records)}
