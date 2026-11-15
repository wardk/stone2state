from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

import numpy as np

from backend.tile_views import GENERATED, WATER, TileSource
from backend.topology import CylindricalTopology
from backend.world import WorldConfig

SIZE = 6
EXTENT_KM = SIZE * 25
TILE = 25
# A river from (0, 1) to the sea at (4, 4); (5, 0) and (5, 1) are also sea.
EDGES = [((0, 1), (1, 1)), ((1, 1), (2, 2)), ((2, 2), (2, 3)), ((2, 3), (3, 3)),
         ((3, 3), (3, 4)), ((3, 4), (4, 4)),
         ((0, 2), (1, 1)), ((1, 2), (2, 2)), ((1, 3), (2, 3)), ((0, 3), (1, 3)),
         ((1, 0), (1, 1)), ((2, 1), (2, 2)), ((3, 2), (3, 3)), ((2, 4), (3, 4)),
         ((0, 0), (1, 0)), ((2, 0), (2, 1)), ((3, 1), (3, 2)), ((0, 4), (1, 3))]
HEIGHTS = {(0, 1): 400.0, (1, 1): 300.0, (2, 2): 200.0, (2, 3): 150.0, (3, 3): 120.0,
           (3, 4): 60.0, (4, 4): -30.0, (5, 0): -30.0, (5, 1): -30.0,
           (0, 2): 420.0, (1, 2): 260.0, (1, 3): 240.0, (0, 3): 330.0, (1, 0): 500.0,
           (2, 1): 280.0, (3, 2): 190.0, (2, 4): 110.0, (0, 0): 620.0, (2, 0): 380.0,
           (3, 1): 250.0, (0, 4): 350.0}


def fixture(seed=7):
    config = WorldConfig(width_km=EXTENT_KM, height_km=EXTENT_KM, grid_width=SIZE,
                         grid_height=SIZE, seed=seed)
    elevation = np.full((SIZE, SIZE), 100.0)
    for (x, y), value in HEIGHTS.items():
        elevation[y, x] = value
    downstream_x = np.full((SIZE, SIZE), -1, dtype=int)
    downstream_y = np.full((SIZE, SIZE), -1, dtype=int)
    for source, destination in EDGES:
        downstream_x[source[1], source[0]] = destination[0]
        downstream_y[source[1], source[0]] = destination[1]
    # Accumulate one unit of runoff per cell down the drainage links.
    count = np.ones((SIZE, SIZE))
    for source, _ in sorted(EDGES, key=lambda edge: -HEIGHTS[edge[0]]):
        target = (downstream_x[source[1], source[0]], downstream_y[source[1], source[0]])
        count[target[1], target[0]] += count[source[1], source[0]]
    volume = 400.0 * 625.0 * 1000.0 * np.repeat(count[None], 4, axis=0)
    seconds = np.asarray(config.hydrology.season_duration_days, dtype=float) * 86400.0
    return SimpleNamespace(
        config=config, topology=CylindricalTopology(EXTENT_KM, EXTENT_KM, SIZE, SIZE),
        elevation=SimpleNamespace(elevation_m=elevation),
        hydrology=SimpleNamespace(
            downstream_x=downstream_x, downstream_y=downstream_y,
            lake_id=np.full((SIZE, SIZE), -1, dtype=int), filled_elevation_m=elevation.copy(),
            seasonal_local_runoff_mm=np.full((4, SIZE, SIZE), 400.0),
            seasonal_discharge_m3_s=volume / seconds[:, None, None]))


def encode(value) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


def by_address(view) -> dict:
    return {(cell["x"], cell["y"]): cell for row in view["children"] for cell in row}


class TileViewTests(unittest.TestCase):
    def setUp(self):
        self.source = TileSource(fixture())

    def test_statuses(self):
        self.assertEqual(self.source.record(1, 1)["status"], GENERATED)
        self.assertEqual(self.source.record(4, 4)["status"], WATER)
        self.assertEqual(self.source.record(3, 4)["status"], GENERATED)
        self.assertEqual(self.source.record(3, 4)["tile"].mode, "shore")
        self.assertEqual(self.source.record(1, 1)["failures"], 0)

    def test_requests_in_any_order_return_identical_bytes(self):
        addresses = [(x, y) for y in range(SIZE) for x in range(SIZE)]
        forward = {address: encode(self.source.tile_payload(*address)) for address in addresses}
        other = TileSource(fixture(), cache_size=2)
        for address in reversed(addresses):
            self.assertEqual(encode(other.tile_payload(*address)), forward[address])
        self.assertEqual(encode(other.region_view(2, 2)), encode(self.source.region_view(2, 2)))
        self.assertEqual(encode(other.local_view(7, 7)), encode(self.source.local_view(7, 7)))
        changed = TileSource(fixture(seed=8))
        self.assertNotEqual(encode(changed.tile_payload(1, 1)), forward[(1, 1)])

    def test_tile_payload_matches_the_tile(self):
        payload = self.source.tile_payload(1, 1)
        tile = self.source.record(1, 1)["tile"]
        self.assertEqual((payload["status"], payload["size"], payload["origin_km"]),
                         (GENERATED, TILE, [25, 25]))
        self.assertEqual(len(payload["surface_m"]), TILE * TILE)
        self.assertEqual(payload["receiver"], [int(value) for value in tile.receiver.ravel()])
        self.assertEqual(payload["outlet"]["receiver"], [2, 2])
        self.assertEqual(sum(payload["checks"].values()), 0)
        water = self.source.tile_payload(4, 4)
        self.assertEqual((water["status"], water["tile_kind"], water["water_level_m"]),
                         (WATER, "ocean", 0.0))
        self.assertNotIn("surface_m", water)

    def test_overlapping_windows_agree(self):
        left, right = self.source.region_view(1, 2), self.source.region_view(2, 2)
        shared = set(by_address(left)) & set(by_address(right))
        self.assertEqual(len(shared), 10 * 15)
        for address in shared:
            self.assertEqual(by_address(left)[address], by_address(right)[address])
        near, far = self.source.local_view(6, 6), self.source.local_view(7, 7)
        shared = set(by_address(near)) & set(by_address(far))
        self.assertEqual(len(shared), 10 * 10)
        for address in shared:
            self.assertEqual(by_address(near)[address], by_address(far)[address])

    def test_local_view_shows_the_tile_cells(self):
        view = self.source.local_view(6, 6)
        self.assertEqual((view["child_width"], view["child_height"]), (15, 15))
        self.assertEqual(view["request"], {"parent_x": 5, "parent_y": 5,
                                           "parent_width": 3, "parent_height": 3})
        tile = self.source.record(1, 1)["tile"]
        cell = by_address(view)[(30, 31)]
        self.assertEqual(cell["terrain_elevation_m"], round(float(tile.surface_m[6, 5]), 2))
        self.assertEqual((cell["parent_x"], cell["parent_y"]), (1, 1))
        kinds = {cell["water_kind"] for row in view["children"] for cell in row}
        self.assertLessEqual(kinds, {"river", "tributary", "dry_land"})

    def test_local_stream_receivers_show_direction_through_portals(self):
        tile = self.source.record(2, 2)["tile"]
        outlet = tile.interface.outlet
        source_x = 2 * TILE + tile.outlet_cell[0]
        source_y = 2 * TILE + tile.outlet_cell[1]
        view = self.source.local_view(source_x // 5, source_y // 5)
        cells = by_address(view)
        stream = cells[(source_x, source_y)]
        self.assertIn(stream["water_kind"], ("river", "tributary"))
        self.assertEqual(stream["downstream_1km"],
                         [outlet.receiver[0] * TILE + outlet.receiver_cell[0],
                          outlet.receiver[1] * TILE + outlet.receiver_cell[1]])
        for cell in cells.values():
            target = cell["downstream_1km"]
            if target is None:
                continue
            self.assertIn(cell["water_kind"], ("river", "tributary"))
            east = (target[0] - cell["x"] + EXTENT_KM // 2) % EXTENT_KM - EXTENT_KM // 2
            south = target[1] - cell["y"]
            self.assertEqual(max(abs(east), abs(south)), 1)

    def test_windows_wrap_at_the_seam_and_clamp_at_the_poles(self):
        view = self.source.region_view(0, 0)
        self.assertEqual(view["request"]["parent_x"], SIZE - 1)
        self.assertEqual(view["request"]["parent_y"], 0)
        columns = [cell["x"] for cell in view["children"][0]]
        self.assertEqual(columns[:5], [25, 26, 27, 28, 29])
        self.assertEqual(columns[5], 0)
        local = self.source.local_view(0, 29)
        self.assertEqual(local["children"][0][0]["x"], EXTENT_KM - 5)
        self.assertEqual(local["children"][-1][0]["y"], EXTENT_KM - 1)
        with self.assertRaises(ValueError):
            self.source.region_view(0, SIZE)

    def test_region_view_aggregates_blocks_and_follows_the_river(self):
        view = self.source.region_view(2, 2)
        cells = by_address(view)
        tile = self.source.record(2, 2)["tile"]
        block = cells[(11, 12)]  # second block across, third block down in parent (2, 2)
        rows, columns = slice(10, 15), slice(5, 10)
        self.assertEqual(block["discharge_m3_s"],
                         round(float(tile.discharge_m3_s[rows, columns].max()), 4))
        dry = ~tile.is_trunk[rows, columns]
        self.assertEqual(block["terrain_elevation_m"],
                         round(float(tile.surface_m[rows, columns][dry].mean()), 2))
        rivers = [cell for cell in cells.values() if cell["water_kind"] == "river"]
        self.assertTrue(rivers)
        for cell in cells.values():
            if cell["tile_status"] != GENERATED:
                continue
            step_x = (cell["downstream_5km"][0] - cell["x"] + 15) % 30 - 15
            step_y = cell["downstream_5km"][1] - cell["y"]
            self.assertEqual(max(abs(step_x), abs(step_y)), 1)
        # The river leaving parent (2, 2) enters parent (2, 3) where its portal says.
        outlet = tile.interface.outlet
        leaving = cells[(10 + tile.outlet_cell[0] // 5, 10 + tile.outlet_cell[1] // 5)]
        self.assertEqual(leaving["downstream_5km"],
                         [10 + outlet.receiver_cell[0] // 5, 15 + outlet.receiver_cell[1] // 5])

    def test_water_tiles_and_shore_water_are_marked(self):
        view = self.source.region_view(4, 4)
        summary = view["validation"]
        self.assertEqual(summary["water_tiles"], 1)
        # Six parents of this block have no receiver in the fixture.
        self.assertEqual(summary["pending_tiles"], 6)
        self.assertEqual(summary["invariant_failures"], 0)
        cells = by_address(view)
        self.assertEqual(cells[(22, 22)]["water_kind"], "ocean")
        self.assertEqual(cells[(22, 22)]["tile_status"], WATER)
        self.assertEqual(cells[(22, 22)]["water_surface_elevation_m"], 0.0)
        # Parent (3, 4) drains east into the sea and carries its shoreline.
        shore = [cell for cell in cells.values() if (cell["parent_x"], cell["parent_y"]) == (3, 4)]
        self.assertTrue(all(cell["tile_status"] == GENERATED for cell in shore))
        kinds = {cell["water_kind"] for cell in shore}
        self.assertIn("ocean", kinds)
        self.assertTrue(kinds & {"dry_land", "river", "tributary"})
        local = by_address(self.source.local_view(19, 22))
        beach = local[(99, 110)]  # the easternmost column of parent (3, 4)
        self.assertEqual((beach["water_kind"], beach["water_surface_elevation_m"]), ("ocean", 0.0))
        self.assertLess(beach["terrain_elevation_m"], 0.0)
        payload = self.source.tile_payload(3, 4)
        self.assertEqual((payload["mode"], payload["body"], payload["outlet_cell"]),
                         ("shore", "ocean", None))
        self.assertEqual(sum(payload["is_water"]), int(self.source.record(3, 4)["tile"].is_water.sum()))


if __name__ == "__main__":
    unittest.main()
