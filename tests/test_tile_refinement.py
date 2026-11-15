from __future__ import annotations

from types import SimpleNamespace
import unittest

import numpy as np

from backend.tile_refinement import (
    EDGE_CLEARANCE_M, LAKE_OUTLET, MOUTH, PORTAL_MARGIN, RIVER, TileParent, _hash,
    record_for_link, scan_tile_skeleton,
)
from backend.topology import CylindricalTopology
from backend.world import WorldConfig

SIZE = 4
TILE = 25
FAILURE_COUNTERS = (
    "links_missing_from_their_record", "river_levels_not_strictly_between",
    "water_links_not_at_body_level", "corners_with_two_water_bodies",
    "edges_with_two_water_bodies", "edge_segments_below_bound", "edge_heights_not_finite",
)


def fixture(edges, heights=None, filled=None, lake_cells=None, seed=7, extent_km=100):
    """A 4 x 4 parent at 100 m; listed cells drain along ``edges``."""
    config = WorldConfig(width_km=extent_km, height_km=extent_km, grid_width=SIZE,
                         grid_height=SIZE, seed=seed)
    elevation = np.full((SIZE, SIZE), 100.0)
    for (x, y), value in (heights or {}).items():
        elevation[y, x] = value
    filled_elevation = elevation.copy()
    for (x, y), value in (filled or {}).items():
        filled_elevation[y, x] = value
    downstream_x = np.full((SIZE, SIZE), -1, dtype=int)
    downstream_y = np.full((SIZE, SIZE), -1, dtype=int)
    for source, destination in edges:
        downstream_x[source[1], source[0]] = destination[0]
        downstream_y[source[1], source[0]] = destination[1]
    lake_id = np.full((SIZE, SIZE), -1, dtype=int)
    for (x, y), value in (lake_cells or {}).items():
        lake_id[y, x] = value
    days = np.asarray(config.hydrology.season_duration_days, dtype=float)
    discharge = np.arange(4 * SIZE * SIZE, dtype=float).reshape(4, SIZE, SIZE) + 1.0
    return SimpleNamespace(
        config=config, topology=CylindricalTopology(extent_km, extent_km, SIZE, SIZE),
        elevation=SimpleNamespace(elevation_m=elevation),
        hydrology=SimpleNamespace(
            downstream_x=downstream_x, downstream_y=downstream_y, lake_id=lake_id,
            filled_elevation_m=filled_elevation, seasonal_discharge_m3_s=discharge),
        expected_volume=lambda x, y: tuple(discharge[:, y, x] * days * 86400.0))


RIVER_EDGES = [((0, 1), (1, 1)), ((1, 1), (2, 2)), ((2, 2), (2, 3))]
RIVER_HEIGHTS = {(0, 1): 400.0, (1, 1): 300.0, (2, 2): 200.0, (2, 3): 150.0, (1, 0): 900.0}


def river():
    return fixture(RIVER_EDGES, heights=RIVER_HEIGHTS)


class HashTests(unittest.TestCase):
    def test_arrays_and_integers_agree(self):
        values = np.arange(50, dtype=np.uint64)
        hashed = _hash(np.uint64(54321), np.uint64(3), values)
        self.assertEqual([int(value) for value in hashed],
                         [_hash(54321, 3, value) for value in range(50)])
        self.assertGreater(len(set(int(value) for value in hashed)), 45)


class LinkTests(unittest.TestCase):
    def test_orthogonal_link_crosses_its_edge_at_one_segment(self):
        parent = river()
        tiles = TileParent.from_parent(parent)
        link = tiles.link(0, 1)
        self.assertEqual((link.kind, link.diagonal, link.receiver), (RIVER, False, (1, 1)))
        self.assertEqual(link.location, ("edge", "v", 1, 1))
        self.assertTrue(PORTAL_MARGIN <= link.segment <= TILE - 1 - PORTAL_MARGIN)
        self.assertEqual(link.source_cell, (TILE - 1, link.segment))
        self.assertEqual(link.receiver_cell, (0, link.segment))
        self.assertTrue(300.0 < link.level_m < 400.0)
        self.assertEqual(link.seasonal_volume_m3, parent.expected_volume(0, 1))

    def test_vertical_link_uses_a_horizontal_edge(self):
        link = TileParent.from_parent(river()).link(2, 2)
        self.assertEqual(link.location, ("edge", "h", 2, 3))
        self.assertEqual(link.source_cell, (link.segment, TILE - 1))
        self.assertEqual(link.receiver_cell, (link.segment, 0))

    def test_diagonal_link_passes_through_a_corner(self):
        tiles = TileParent.from_parent(river())
        link = tiles.link(1, 1)
        self.assertTrue(link.diagonal)
        self.assertEqual(link.location, ("corner", 2, 2))
        self.assertIsNone(link.segment)
        self.assertEqual((link.source_cell, link.receiver_cell), ((TILE - 1, TILE - 1), (0, 0)))
        corner = tiles.corner(2, 2)
        self.assertEqual(corner.links, (link,))
        self.assertEqual(corner.height_m, link.level_m)
        self.assertTrue(200.0 < link.level_m < 300.0)

    def test_link_across_the_seam(self):
        tiles = TileParent.from_parent(fixture([((0, 2), (3, 2))], heights={(0, 2): 150.0}))
        link = tiles.link(0, 2)
        self.assertEqual(link.location, ("edge", "v", 0, 2))
        self.assertEqual(link.source_cell[0], 0)
        self.assertEqual(link.receiver_cell[0], TILE - 1)
        self.assertEqual(tiles.tile_interface(3, 2).edges["e"].link, link)
        self.assertEqual(tiles.tile_interface(0, 2).edges["w"].link, link)

    def test_mouth_ends_at_the_body_level_without_a_fixed_position(self):
        tiles = TileParent.from_parent(
            fixture([((1, 1), (2, 1)), ((1, 2), (2, 1))], heights={(2, 1): -30.0}))
        straight, diagonal = tiles.link(1, 1), tiles.link(1, 2)
        self.assertEqual((straight.kind, straight.level_m, straight.segment), (MOUTH, 0.0, None))
        self.assertIsNone(straight.source_cell)
        self.assertEqual((diagonal.kind, diagonal.level_m), (MOUTH, 0.0))
        self.assertEqual(diagonal.source_cell, (TILE - 1, 0))
        self.assertEqual(tiles.corner(2, 2).height_m, 0.0)

    def test_lake_is_open_water_with_an_outlet_and_mouths(self):
        tiles = TileParent.from_parent(fixture(
            [((0, 1), (1, 1)), ((1, 1), (2, 1)), ((2, 1), (3, 1))],
            heights={(1, 1): 80.0, (2, 1): 90.0, (0, 1): 130.0},
            filled={(1, 1): 100.0, (2, 1): 100.0}, lake_cells={(1, 1): 0, (2, 1): 0}))
        lake_level = float(tiles.contract.water_level_m[1, 1])
        self.assertIsNone(tiles.link(1, 1))
        inflow, outflow = tiles.link(0, 1), tiles.link(2, 1)
        self.assertEqual((inflow.kind, inflow.level_m), (MOUTH, lake_level))
        self.assertEqual((outflow.kind, outflow.level_m), (LAKE_OUTLET, lake_level))
        self.assertIsNotNone(outflow.segment)
        interface = tiles.tile_interface(1, 1)
        for side in "nesw":
            self.assertEqual(interface.edges[side].kind, "open_water")
            self.assertEqual(set(interface.edges[side].heights_m), {lake_level})
        self.assertEqual(interface.corners["nw"].water_body, "lake:0")
        self.assertEqual(tiles.tile_interface(3, 1).inlets, (outflow,))


class SharedRecordTests(unittest.TestCase):
    def test_neighbours_read_the_same_records(self):
        tiles = TileParent.from_parent(river())
        for y in range(SIZE):
            for x in range(SIZE):
                here = tiles.tile_interface(x, y)
                east = tiles.tile_interface((x + 1) % SIZE, y)
                self.assertEqual(here.edges["e"], east.edges["w"])
                self.assertEqual(here.corners["ne"], east.corners["nw"])
                self.assertEqual(here.corners["se"], east.corners["sw"])
                if y + 1 < SIZE:
                    south = tiles.tile_interface(x, y + 1)
                    self.assertEqual(here.edges["s"], south.edges["n"])
                    self.assertEqual(here.corners["sw"], south.corners["nw"])

    def test_records_do_not_depend_on_request_order_or_instance(self):
        first, second = TileParent.from_parent(river()), TileParent.from_parent(river())
        addresses = [(x, y) for y in range(SIZE) for x in range(SIZE)]
        forward = {address: first.tile_interface(*address) for address in addresses}
        backward = {address: second.tile_interface(*address) for address in reversed(addresses)}
        self.assertEqual(forward, backward)

    def test_seed_changes_the_hashed_parts(self):
        one = TileParent.from_parent(fixture(RIVER_EDGES, heights=RIVER_HEIGHTS, seed=1))
        two = TileParent.from_parent(fixture(RIVER_EDGES, heights=RIVER_HEIGHTS, seed=2))
        self.assertNotEqual(one.edge("v", 1, 2).heights_m, two.edge("v", 1, 2).heights_m)
        self.assertNotEqual(one.link(0, 1).level_m, two.link(0, 1).level_m)

    def test_a_distant_parent_does_not_change_a_tile(self):
        near = TileParent.from_parent(river()).tile_interface(1, 0)
        changed = dict(RIVER_HEIGHTS)
        changed[(1, 3)] = 2500.0
        far = TileParent.from_parent(fixture(RIVER_EDGES, heights=changed)).tile_interface(1, 0)
        self.assertEqual(near, far)

    def test_interface_lists_inlets_and_outlet(self):
        tiles = TileParent.from_parent(river())
        interface = tiles.tile_interface(1, 1)
        self.assertEqual(interface.inlets, (tiles.link(0, 1),))
        self.assertEqual(interface.outlet, tiles.link(1, 1))
        self.assertEqual(tiles.tile_interface(2, 2).inlets, (tiles.link(1, 1),))
        self.assertIsNone(tiles.tile_interface(2, 3).outlet)


class EdgeTests(unittest.TestCase):
    def test_divide_edge_stays_above_both_outlets_and_dips_to_its_portal(self):
        tiles = TileParent.from_parent(river())
        edge = tiles.edge("v", 1, 1)
        link = tiles.link(0, 1)
        self.assertEqual((edge.kind, edge.link), ("divide", link))
        self.assertEqual(len(edge.heights_m), TILE)
        self.assertEqual(edge.heights_m[link.segment], link.level_m)
        self.assertEqual(edge.lower_bound_m, link.level_m)
        dry = [height for index, height in enumerate(edge.heights_m) if index != link.segment]
        self.assertGreaterEqual(min(dry), link.level_m + EDGE_CLEARANCE_M)

    def test_edge_without_a_link_clears_the_higher_outlet(self):
        tiles = TileParent.from_parent(river())
        edge = tiles.edge("h", 1, 1)  # between the 900 m cell and the river cell
        self.assertIsNone(edge.link)
        self.assertGreaterEqual(min(edge.heights_m), 900.0 + EDGE_CLEARANCE_M)

    def test_world_boundary_edges_have_one_parent(self):
        tiles = TileParent.from_parent(river())
        north, south = tiles.edge("h", 2, 0), tiles.edge("h", 2, SIZE)
        self.assertEqual((north.kind, north.parents), ("boundary", (None, (2, 0))))
        self.assertEqual((south.kind, south.parents), ("boundary", ((2, SIZE - 1), None)))
        self.assertEqual(len(tiles.corner(2, 0).parents), 2)
        with self.assertRaises(ValueError):
            tiles.edge("v", 0, SIZE)

    def test_parent_cells_must_be_square_whole_kilometres(self):
        with self.assertRaises(ValueError):
            TileParent.from_parent(fixture([], extent_km=90))


class ScanTests(unittest.TestCase):
    def test_scan_passes_and_finds_every_link(self):
        tiles = TileParent.from_parent(fixture(
            RIVER_EDGES + [((3, 0), (3, 1))],
            heights={**RIVER_HEIGHTS, (3, 0): 50.0, (3, 1): -20.0}))
        report = scan_tile_skeleton(tiles)
        for counter in FAILURE_COUNTERS:
            self.assertEqual(report[counter], 0, counter)
        self.assertEqual(report["links"], {RIVER: 3, MOUTH: 1, LAKE_OUTLET: 0})
        self.assertEqual(report["diagonal_links"], 1)
        self.assertEqual(report["corners_with_a_link"], 1)
        for y in range(SIZE):
            for x in range(SIZE):
                link = tiles.link(x, y)
                if link is not None:
                    record = record_for_link(tiles, link)
                    self.assertIn(link, getattr(record, "links", (getattr(record, "link", None),)))

    def test_scan_counts_crossing_diagonals(self):
        tiles = TileParent.from_parent(fixture(
            [((0, 0), (1, 1)), ((1, 0), (0, 1))], heights={(0, 0): 300.0, (1, 0): 300.0}))
        self.assertEqual(scan_tile_skeleton(tiles)["corners_with_crossing_links"], 1)


if __name__ == "__main__":
    unittest.main()
