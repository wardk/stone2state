from __future__ import annotations

from types import SimpleNamespace
import unittest

import numpy as np

from backend.tile_interior import (
    PORTAL, SHORE, UnsupportedTile, _target, generate_tile, tile_group, tile_quality,
    validate_tile,
)
from backend.tile_refinement import LAKE_OUTLET, MOUTH, TileParent
from backend.topology import CylindricalTopology
from backend.world import WorldConfig

SIZE = 6
EXTENT_KM = SIZE * 25
TILE = 25
LAST = TILE - 1
# A river from (0, 1) to the sea at (4, 3); an island at (1, 4); a corner
# mouth from (4, 0) into the sea at (5, 1); and a lake at (5, 5) fed from
# (4, 5), spilling across the seam to (0, 5), which drains north to the sea.
EDGES = [((0, 1), (1, 1)), ((1, 1), (2, 2)), ((2, 2), (2, 3)), ((2, 3), (3, 3)),
         ((3, 3), (4, 3)), ((1, 4), (1, 5)), ((4, 0), (5, 1)),
         ((4, 5), (5, 5)), ((5, 5), (0, 5)), ((0, 5), (0, 4))]
OCEAN = [(4, 2), (4, 3), (4, 4), (0, 4), (2, 4), (1, 3), (1, 5), (5, 1)]
HEIGHTS = {(0, 1): 400.0, (1, 1): 300.0, (2, 2): 200.0, (2, 3): 150.0, (3, 3): 120.0,
           (1, 0): 900.0, (1, 4): 60.0, (4, 0): 40.0, (4, 5): 150.0, (5, 5): 80.0,
           (0, 5): 95.0, **{cell: -30.0 for cell in OCEAN}}
FILLED = {(5, 5): 100.0}
LAKE_CELLS = {(5, 5): 0}


def fixture(heights=None, seed=7, broken_budget=False):
    config = WorldConfig(width_km=EXTENT_KM, height_km=EXTENT_KM, grid_width=SIZE,
                         grid_height=SIZE, seed=seed)
    elevation = np.full((SIZE, SIZE), 100.0)
    for (x, y), value in (heights or HEIGHTS).items():
        elevation[y, x] = value
    filled = elevation.copy()
    for (x, y), value in FILLED.items():
        filled[y, x] = value
    downstream_x = np.full((SIZE, SIZE), -1, dtype=int)
    downstream_y = np.full((SIZE, SIZE), -1, dtype=int)
    lake_id = np.full((SIZE, SIZE), -1, dtype=int)
    for (x, y), value in LAKE_CELLS.items():
        lake_id[y, x] = value
    count = np.ones((SIZE, SIZE))
    for source, destination in sorted(EDGES, key=lambda edge: -filled[edge[0][1], edge[0][0]]):
        downstream_x[source[1], source[0]] = destination[0]
        downstream_y[source[1], source[0]] = destination[1]
        count[destination[1], destination[0]] += count[source[1], source[0]]
    volume = 10.0 * 625.0 * 1000.0 * np.repeat(count[None], 4, axis=0)
    if broken_budget:
        volume[1, 1, 1] *= 1.25
    seconds = np.asarray(config.hydrology.season_duration_days, dtype=float) * 86400.0
    return SimpleNamespace(
        config=config, topology=CylindricalTopology(EXTENT_KM, EXTENT_KM, SIZE, SIZE),
        elevation=SimpleNamespace(elevation_m=elevation),
        hydrology=SimpleNamespace(
            downstream_x=downstream_x, downstream_y=downstream_y, lake_id=lake_id,
            filled_elevation_m=filled,
            seasonal_local_runoff_mm=np.full((4, SIZE, SIZE), 10.0),
            seasonal_discharge_m3_s=volume / seconds[:, None, None]))


def follow(tile, column, row):
    """Cells from ``(column, row)`` down to where the water leaves the tile."""
    path = [(column, row)]
    while tile.receiver[path[-1][1], path[-1][0]] >= 0:
        target = int(tile.receiver[path[-1][1], path[-1][0]])
        path.append((target % tile.size, target // tile.size))
        if len(path) > tile.size ** 2:
            raise AssertionError("receivers form a cycle")
    return path


class TileCase(unittest.TestCase):
    def setUp(self):
        self.tiles = TileParent.from_parent(fixture())

    def assert_valid(self, tile):
        for name, count in validate_tile(self.tiles, tile).items():
            self.assertEqual(count, 0, name)


class InlandTileTests(TileCase):
    def test_river_tile_joins_its_inlet_to_its_outlet(self):
        tile = generate_tile(self.tiles, 1, 1)
        self.assert_valid(tile)
        self.assertEqual((tile.mode, tile_group(self.tiles, tile.interface)), (PORTAL, "inland"))
        inlet, outlet = tile.interface.inlets[0], tile.interface.outlet
        path = follow(tile, *inlet.receiver_cell)
        self.assertEqual(path[-1], outlet.source_cell)
        self.assertEqual(tile.outlet_cell, (LAST, LAST))
        levels = [float(tile.water_level_m[row, column]) for column, row in path]
        self.assertTrue(all(tile.is_trunk[row, column] for column, row in path))
        self.assertTrue(all(upper > lower for upper, lower in zip(levels, levels[1:])))
        self.assertLessEqual(levels[0], inlet.level_m)
        self.assertEqual(levels[-1], outlet.level_m)
        self.assertTrue(np.all(np.isnan(tile.water_level_m[~tile.is_trunk])))
        self.assertFalse(tile.is_water.any())

    def test_every_cell_drains_downhill_to_the_outlet(self):
        tile = generate_tile(self.tiles, 2, 2)
        self.assert_valid(tile)
        for row in range(0, TILE, 6):
            for column in range(0, TILE, 6):
                if tile.is_water[row, column]:
                    continue
                path = follow(tile, column, row)
                self.assertEqual(path[-1], tile.outlet_cell)
                levels = [float(tile.drainage_level_m[r, c]) for c, r in path]
                self.assertTrue(all(upper > lower for upper, lower in zip(levels, levels[1:])))
        dry = ~tile.is_trunk & ~tile.is_water
        self.assertTrue(np.all(tile.fill_m[dry] >= 0))
        self.assertTrue(np.all(tile.surface_m[tile.is_trunk] < tile.water_level_m[tile.is_trunk]))

    def test_headwater_tile_has_a_trunk_without_inlets(self):
        tile = generate_tile(self.tiles, 0, 1)
        self.assertEqual(tile.interface.inlets, ())
        self.assert_valid(tile)
        self.assertGreater(int(tile.is_trunk.sum()), 1)
        self.assertLessEqual(float(np.nanmax(tile.water_level_m)), 400.0)

    def test_outlet_carries_the_parent_outflow(self):
        tile = generate_tile(self.tiles, 2, 2)
        column, row = tile.outlet_cell
        np.testing.assert_allclose(tile.seasonal_volume_m3[:, row, column],
                                   self.tiles.seasonal_outflow_m3[:, 2, 2], rtol=1e-12)
        np.testing.assert_allclose(tile.seasonal_volume_m3[:, ~tile.is_water].min(),
                                   self.tiles.seasonal_local_runoff_m3[:, 2, 2].min()
                                   / int((~tile.is_water).sum()))
        broken = TileParent.from_parent(fixture(broken_budget=True))
        self.assertEqual(validate_tile(broken, generate_tile(broken, 1, 1))["budget_mismatch"], 1)

    def test_tile_is_repeatable_and_ignores_distant_parents(self):
        first = generate_tile(self.tiles, 1, 1)
        again = generate_tile(TileParent.from_parent(fixture()), 1, 1)
        changed = dict(HEIGHTS)
        changed[(4, 5)] = 2500.0  # more than two parent cells away
        far = generate_tile(TileParent.from_parent(fixture(heights=changed)), 1, 1)
        other_seed = generate_tile(TileParent.from_parent(fixture(seed=8)), 1, 1)
        for name in ("surface_m", "drainage_level_m", "receiver", "seasonal_volume_m3"):
            np.testing.assert_array_equal(getattr(first, name), getattr(again, name))
            np.testing.assert_array_equal(getattr(first, name), getattr(far, name))
        self.assertFalse(np.array_equal(first.surface_m, other_seed.surface_m))

    def test_water_parents_and_parents_without_an_outlet_have_no_interior(self):
        with self.assertRaises(UnsupportedTile):
            generate_tile(self.tiles, 4, 3)  # ocean
        with self.assertRaises(UnsupportedTile):
            generate_tile(self.tiles, 5, 5)  # lake
        with self.assertRaises(UnsupportedTile):
            generate_tile(self.tiles, 3, 0)  # land without a receiver

    def test_quality_measures_are_reported(self):
        quality = tile_quality(generate_tile(self.tiles, 1, 1))
        self.assertEqual(quality["cells_below_adjacent_trunk_share"], 0.0)
        self.assertEqual(quality["open_water_share"], 0.0)
        self.assertGreaterEqual(quality["max_fill_m"], 0.0)


class ShoreTileTests(TileCase):
    def test_coast_tile_carries_the_shoreline_and_ends_its_river_there(self):
        tile = generate_tile(self.tiles, 3, 3)
        self.assert_valid(tile)
        self.assertEqual((tile.mode, tile.body_name, tile.body_level_m, tile.shore_sides),
                         (SHORE, "ocean", 0.0, ("e",)))
        self.assertIsNone(tile.outlet_cell)
        self.assertEqual(tile.interface.outlet.kind, MOUTH)
        self.assertTrue(tile.is_water[:, LAST].all())
        self.assertFalse(tile.is_water[:, 0].any())
        reach = tile.is_water.sum(axis=1)
        self.assertTrue(1 <= reach.min() and reach.max() <= 10)
        self.assertGreater(len(set(reach.tolist())), 1)
        self.assertTrue(np.all(tile.water_level_m[tile.is_water] == 0.0))
        self.assertTrue(np.all(tile.surface_m[tile.is_water] < 0.0))
        self.assertTrue(np.all(tile.drainage_level_m[~tile.is_water] > 0.0))
        path = follow(tile, *tile.interface.inlets[0].receiver_cell)
        self.assertTrue(tile.is_water[path[-1][1], path[-1][0]])
        self.assertTrue(all(tile.is_trunk[row, column] for column, row in path[:-1]))

    def test_open_water_receives_the_parent_outflow(self):
        tile = generate_tile(self.tiles, 3, 3)
        received = tile.seasonal_volume_m3[:, tile.is_water].sum(axis=1)
        np.testing.assert_allclose(received, self.tiles.seasonal_outflow_m3[:, 3, 3], rtol=1e-12)
        self.assertTrue(np.all(tile.discharge_m3_s[tile.is_water] == 0.0))

    def test_island_keeps_land_in_the_middle(self):
        tile = generate_tile(self.tiles, 1, 4)
        self.assert_valid(tile)
        self.assertEqual(set(tile.shore_sides), {"w", "e", "n", "s"})
        for border in (tile.is_water[0], tile.is_water[LAST],
                       tile.is_water[:, 0], tile.is_water[:, LAST]):
            self.assertTrue(border.all())
        self.assertFalse(tile.is_water[TILE // 2, TILE // 2])
        self.assertGreater(float(tile.surface_m[TILE // 2, TILE // 2]), 30.0)
        self.assertTrue(0.3 < tile.is_water.mean() < 0.95)
        self.assertGreater(int(tile.is_trunk.sum()), 0)

    def test_neighbouring_coast_tiles_agree_where_their_shorelines_meet(self):
        heights = dict(HEIGHTS)
        heights[(3, 2)] = 130.0
        heights[(3, 4)] = 110.0
        tiles = TileParent.from_parent(fixture(heights=heights))
        # (3, 2) and (3, 4) have no receiver here, so compare through the mask.
        from backend.tile_interior import _shore_water
        north = _shore_water(tiles, tiles.tile_interface(3, 2), ("e",), TILE).reshape(TILE, TILE)
        middle = _shore_water(tiles, tiles.tile_interface(3, 3), ("e",), TILE).reshape(TILE, TILE)
        south = _shore_water(tiles, tiles.tile_interface(3, 4), ("e",), TILE).reshape(TILE, TILE)
        self.assertEqual(int(north[LAST].sum()), int(middle[0].sum()))
        self.assertEqual(int(middle[LAST].sum()), int(south[0].sum()))

    def test_corner_mouth_reaches_the_sea_through_its_corner_cell(self):
        tile = generate_tile(self.tiles, 4, 0)
        self.assert_valid(tile)
        self.assertEqual((tile.mode, tile_group(self.tiles, tile.interface)),
                         (SHORE, "corner_mouth"))
        self.assertIsNone(tile.outlet_cell)
        self.assertEqual(float(tile.drainage_level_m[LAST, LAST]), 0.0)
        self.assertTrue(tile.is_water[LAST, LAST])
        self.assertTrue(tile.hydraulic_water[LAST, LAST])
        self.assertTrue(np.all(tile.water_kind_code[tile.is_water] == 1))

    def test_water_a_tile_does_not_drain_to_has_a_shore_without_diverting_its_river(self):
        tile = generate_tile(self.tiles, 2, 3)  # sea to the west and south, drains east
        self.assert_valid(tile)
        self.assertEqual(tile_group(self.tiles, tile.interface), "beside_water")
        self.assertTrue(tile.is_water[:, 0].all())
        self.assertTrue(tile.is_water[LAST, :].all())
        self.assertFalse(tile.hydraulic_water.any())
        self.assertEqual(tile.mode, PORTAL)
        self.assertEqual(int(tile.leaves_tile.sum()), 1)

    def test_diagonal_water_corner_joins_neighbouring_shore_masks(self):
        # The ocean at (1, 3) touches (2, 2) only diagonally. Its corner
        # cap must match the north edge of the shore tile below it.
        diagonal = generate_tile(self.tiles, 2, 2)
        below = generate_tile(self.tiles, 2, 3)
        self.assert_valid(diagonal)
        self.assert_valid(below)
        self.assertTrue(diagonal.is_water[LAST, 0])
        self.assertEqual(diagonal.water_kind_code[LAST, 0], 1)
        np.testing.assert_array_equal(diagonal.is_water[LAST], below.is_water[0])
        self.assertFalse(diagonal.hydraulic_water.any())


class LakeTileTests(TileCase):
    def test_diagonal_lake_outlet_does_not_make_a_dry_spit_through_lake(self):
        parent = fixture(seed=8)
        # Replace the ocean corner with land and send the lake outlet into it.
        parent.elevation.elevation_m[4, 4] = 80.0
        parent.hydrology.filled_elevation_m[4, 4] = 80.0
        parent.hydrology.downstream_x[5, 5] = 4
        parent.hydrology.downstream_y[5, 5] = 4
        parent.hydrology.downstream_x[4, 4] = 4
        parent.hydrology.downstream_y[4, 4] = 3
        tile = generate_tile(TileParent.from_parent(parent), 4, 4)
        self.assertEqual(tile.interface.inlets[0].kind, LAKE_OUTLET)
        self.assertEqual(tile.interface.inlets[0].receiver_cell, (LAST, LAST))
        contact = tile.inlet_cells[0]
        lake = tile.inlet_water_cells[0]
        self.assertIsNotNone(lake)
        self.assertTrue(tile.is_trunk[contact[1], contact[0]])
        self.assertFalse(tile.is_water[contact[1], contact[0]])
        self.assertTrue(tile.is_water[lake[1], lake[0]])
        self.assertEqual(abs(contact[0]-lake[0])+abs(contact[1]-lake[1]), 1)
        self.assertTrue((tile.water_kind_code == 2).any())

    def test_tile_draining_into_a_lake_carries_its_shore(self):
        lake_level = float(self.tiles.contract.water_level_m[5, 5])
        tile = generate_tile(self.tiles, 4, 5)
        self.assert_valid(tile)
        self.assertEqual((tile.mode, tile.body_name, tile.body_level_m),
                         (SHORE, "lake:0", lake_level))
        self.assertTrue(tile.is_water[:, LAST].all())
        self.assertTrue(np.all(tile.water_level_m[tile.water_kind_code == 2] == lake_level))

    def test_lake_outlet_enters_the_exit_tile_at_the_lake_level(self):
        lake_level = float(self.tiles.contract.water_level_m[5, 5])
        tile = generate_tile(self.tiles, 0, 5)
        self.assert_valid(tile)
        inlet = tile.interface.inlets[0]
        self.assertEqual((inlet.kind, inlet.level_m), (LAKE_OUTLET, lake_level))
        self.assertEqual(inlet.receiver_cell[0], 0)
        # The lake enters along the west shore; the parent's flow still
        # crosses the tile and leaves toward the sea to the east and north.
        self.assertEqual((tile.body_name, tile.shore_sides), ("ocean", ("e", "n")))
        self.assertTrue((tile.water_kind_code == 2).any())
        self.assertTrue((tile.water_kind_code == 1).any())
        column, row = tile.inlet_cells[0]
        self.assertTrue(tile.is_trunk[row, column])
        self.assertLessEqual(float(tile.water_level_m[row, column]), lake_level)
        path = follow(tile, column, row)
        self.assertTrue(tile.is_water[path[-1][1], path[-1][0]])
        self.assertTrue(np.all(tile.water_level_m[tile.water_kind_code == 1] == 0.0))
        self.assertTrue(np.all(tile.water_level_m[tile.water_kind_code == 2] == lake_level))

    def test_lake_outlet_contact_is_exposed_in_both_maps(self):
        from backend.tile_views import TileSource
        source = TileSource(fixture())
        tile = source.record(0, 5)["tile"]
        contact = tile.inlet_cells[0]
        water = tile.inlet_water_cells[0]
        cell = source._local_cell(source.record(0, 5), *contact)
        self.assertEqual(cell["inlet_water_1km"], [water[0], 125 + water[1]])
        mosaic = source.mosaic_view(2, 3, "water")
        index = (100 + contact[1]) * 125 + contact[0]
        water_index = (100 + water[1]) * 125 + water[0]
        self.assertEqual(mosaic["inlet_water"][index], water_index)
        self.assertEqual(mosaic["water"][water_index], 2)


class TargetTests(unittest.TestCase):
    def test_agreeing_edges_give_their_plane(self):
        position = (np.arange(TILE) + 0.5) / TILE
        plane = lambda across, down: 100.0 + 40.0 * across + 10.0 * down
        target = _target(plane(0, position), plane(1, position),
                         plane(position, 0), plane(position, 1), TILE)
        expected = plane(position[None, :], position[:, None])
        self.assertLess(float(np.abs(target - expected).max()), 1.0)

    def test_border_rows_follow_their_own_edge_when_corners_disagree(self):
        flat = np.full(TILE, 100.0)
        target = _target(np.full(TILE, 400.0), flat, flat, flat, TILE)
        self.assertGreater(float(target[TILE // 2, 0]), 390.0)
        self.assertLess(float(target[LAST, TILE // 2]), 110.0)
        self.assertLess(float(target[TILE // 2, LAST]), 110.0)


if __name__ == "__main__":
    unittest.main()
