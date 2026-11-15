from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace

import numpy as np

from backend.generation import generate_world
from backend.hydrology import generate_hydrology
from backend.ocean_connectivity import connected_ocean
from backend.surface_classes import SURFACE_LAKE, SURFACE_OCEAN
from backend.topology import CylindricalTopology
from backend.world import HydrologyConfig, TectonicsConfig, WorldConfig


def small_config(seed: int = 808) -> WorldConfig:
    return WorldConfig(
        width_km=1800,
        height_km=1100,
        grid_width=72,
        grid_height=44,
        seed=seed,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
        hydrology=HydrologyConfig(
            river_min_discharge_m3_s=12.0,
            river_min_drainage_area_km2=2500.0,
        ),
    )


class HydrologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=small_config())

    def test_standalone_hydrology_respects_explicit_sea_level(self):
        topology = CylindricalTopology(800, 400, 8, 4)
        elevation = np.tile(np.array([-50, 50, 150, 200, 250, 200, 150, 50]), (4, 1))
        layer = generate_hydrology(
            HydrologyConfig(), topology, elevation, np.full((4, 8), 1000.0),
            sea_level_m=100,
        )
        ocean = elevation < 100
        self.assertTrue(np.all(layer.discharge_m3_s[ocean] == 0))
        self.assertTrue(np.all(layer.local_runoff_mm[ocean] == 0))
        self.assertTrue(np.all(layer.lake_id[ocean] == -1))
        self.assertTrue(np.all(layer.discharge_m3_s[~ocean] > 0))

    def test_hydrology_is_deterministic(self):
        other = generate_world(config=small_config())
        for first, second in (
            (self.world.hydrology.filled_elevation_m, other.hydrology.filled_elevation_m),
            (self.world.hydrology.downstream_x, other.hydrology.downstream_x),
            (self.world.hydrology.downstream_y, other.hydrology.downstream_y),
            (self.world.hydrology.watershed_id, other.hydrology.watershed_id),
            (self.world.hydrology.discharge_m3_s, other.hydrology.discharge_m3_s),
            (self.world.hydrology.stream_order, other.hydrology.stream_order),
            (self.world.hydrology.river_segment_id, other.hydrology.river_segment_id),
        ):
            np.testing.assert_array_equal(first, second)
        self.assertEqual(self.world.hydrology.river_nodes, other.hydrology.river_nodes)
        self.assertEqual(self.world.hydrology.river_segments, other.hydrology.river_segments)
        self.assertEqual(self.world.hydrology.lakes, other.hydrology.lakes)

    def test_every_land_route_is_acyclic_and_reaches_an_outlet(self):
        hydrology = self.world.hydrology
        land = hydrology.surface_class_code != SURFACE_OCEAN
        h, w = land.shape
        state = np.zeros((h, w), dtype=np.int8)

        def visit(start_x: int, start_y: int) -> None:
            path: list[tuple[int, int]] = []
            x, y = start_x, start_y
            while land[y, x] and state[y, x] == 0:
                state[y, x] = 1
                path.append((x, y))
                x, y = int(hydrology.downstream_x[y, x]), int(hydrology.downstream_y[y, x])
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
            if land[y, x]:
                self.assertEqual(state[y, x], 2, "drainage route contains a cycle")
            for px, py in path:
                state[py, px] = 2

        for y, x in np.argwhere(land):
            if state[y, x] == 0:
                visit(int(x), int(y))

    def test_flow_conserves_runoff_at_ocean_outlets(self):
        hydrology = self.world.hydrology
        land = hydrology.surface_class_code != SURFACE_OCEAN
        mouth = np.zeros(land.shape, dtype=bool)
        for y, x in np.argwhere(land):
            dx = int(hydrology.downstream_x[y, x])
            dy = int(hydrology.downstream_y[y, x])
            if not land[dy, dx]:
                mouth[y, x] = True

        cell_area_km2 = self.world.topology.cell_width_km * self.world.topology.cell_height_km
        seconds_per_year = 365.2425 * 24 * 60 * 60
        generated = float(np.sum(hydrology.local_runoff_mm) * cell_area_km2 * 1000 / seconds_per_year)
        delivered = float(np.sum(hydrology.discharge_m3_s[mouth]))
        self.assertAlmostEqual(delivered, generated, places=9)

    def test_nonflat_routes_use_the_steepest_neighboring_drop(self):
        hydrology = self.world.hydrology
        land = hydrology.surface_class_code != SURFACE_OCEAN
        topology = self.world.topology
        for y_value, x_value in np.argwhere(land & (hydrology.lake_id < 0)):
            x, y = int(x_value), int(y_value)
            current = float(hydrology.filled_elevation_m[y, x])
            candidates = []
            for offset_x, offset_y in (
                (-1, -1), (0, -1), (1, -1), (-1, 0),
                (1, 0), (-1, 1), (0, 1), (1, 1),
            ):
                neighbor = topology.neighbor_cell(x, y, offset_x, offset_y)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                neighbor_height = float(hydrology.filled_elevation_m[ny, nx])
                if land[ny, nx] and neighbor_height >= current - 1e-9:
                    continue
                distance = np.hypot(
                    offset_x * topology.cell_width_km,
                    offset_y * topology.cell_height_km,
                )
                candidates.append(((current - neighbor_height) / distance, nx, ny))
            if not candidates:
                continue
            dx, dy = int(hydrology.downstream_x[y, x]), int(hydrology.downstream_y[y, x])
            distance = topology.distance(topology.cell_center(x, y), topology.cell_center(dx, dy))
            selected_slope = (
                current - float(hydrology.filled_elevation_m[dy, dx])
            ) / distance
            self.assertAlmostEqual(selected_slope, max(item[0] for item in candidates))

    def test_seam_neighbor_can_drain_directly_to_ocean(self):
        topology = CylindricalTopology(800, 500, 8, 5)
        elevation = np.full((5, 8), 100.0)
        elevation[:, 0] = -10.0
        precipitation = np.full((5, 8), 1000.0)
        config = WorldConfig(width_km=800, height_km=500, grid_width=8, grid_height=5)
        layer = generate_hydrology(config.hydrology, topology, elevation, precipitation, sea_level_m=config.landscape_foundation.elevation.sea_level_m)
        self.assertEqual(int(layer.downstream_x[2, 7]), 0)
        self.assertLessEqual(abs(int(layer.downstream_y[2, 7]) - 2), 1)

    def test_nonflat_cell_uses_steepest_filled_surface_gradient(self):
        topology = CylindricalTopology(800, 500, 8, 5)
        elevation = np.full((5, 8), 200.0)
        elevation[:, 0] = -10.0
        elevation[2, 2] = 100.0
        elevation[2, 1] = 90.0
        elevation[1, 1] = 80.0
        precipitation = np.full((5, 8), 1000.0)
        config = WorldConfig(width_km=800, height_km=500, grid_width=8, grid_height=5)
        layer = generate_hydrology(config.hydrology, topology, elevation, precipitation, sea_level_m=config.landscape_foundation.elevation.sea_level_m)
        # The 20 m diagonal drop is steeper per kilometre than the 10 m
        # cardinal drop, regardless of priority-flood discovery order.
        self.assertEqual(
            (int(layer.downstream_x[2, 2]), int(layer.downstream_y[2, 2])),
            (1, 1),
        )

    def test_closed_depression_becomes_an_explainable_lake(self):
        topology = CylindricalTopology(900, 700, 9, 7)
        elevation = np.full((7, 9), 100.0)
        elevation[:, 0] = -10.0
        elevation[3, 4] = 40.0
        precipitation = np.full((7, 9), 900.0)
        config = WorldConfig(width_km=900, height_km=700, grid_width=9, grid_height=7)
        layer = generate_hydrology(config.hydrology, topology, elevation, precipitation, sea_level_m=config.landscape_foundation.elevation.sea_level_m)
        self.assertEqual(float(layer.filled_elevation_m[3, 4]), 100.0)
        self.assertEqual(float(layer.lake_depth_m[3, 4]), 60.0)
        self.assertGreaterEqual(int(layer.lake_id[3, 4]), 0)
        self.assertEqual(len(layer.lakes), 1)

        lake = layer.lakes[0]
        for y, x in np.argwhere(layer.lake_id == lake.id):
            cx, cy = int(x), int(y)
            while layer.lake_id[cy, cx] == lake.id:
                last_lake_cell = (cx, cy)
                cx = int(layer.downstream_x[cy, cx])
                cy = int(layer.downstream_y[cy, cx])
            self.assertEqual(last_lake_cell, (lake.outlet_x, lake.outlet_y))
            self.assertEqual((cx, cy), (lake.downstream_x, lake.downstream_y))

    def test_enclosed_below_sea_basin_is_a_lake_not_ocean(self):
        topology = CylindricalTopology(900, 700, 9, 7)
        elevation = np.full((7, 9), 100.0)
        elevation[:, 0] = -10.0  # Connected to the polar marine boundary.
        elevation[3, 4] = -25.0  # Enclosed by the 100 m rim.
        layer = generate_hydrology(HydrologyConfig(), topology, elevation,
                                   np.full((7, 9), 900.0), sea_level_m=0.0)
        self.assertEqual(int(layer.surface_class_code[3, 4]), SURFACE_LAKE)
        self.assertEqual(float(layer.filled_elevation_m[3, 4]), 100.0)
        self.assertEqual(float(layer.lake_depth_m[3, 4]), 125.0)
        self.assertEqual(len(layer.lakes), 1)
        self.assertEqual(layer.lakes[0].surface_elevation_m, 100.0)
        self.assertEqual(int(layer.surface_class_code[3, 0]), SURFACE_OCEAN)
        basin_id = int(layer.enclosed_basin_id[3, 4])
        self.assertGreaterEqual(basin_id, 0)
        basin = layer.enclosed_basins[basin_id]
        self.assertEqual(basin["spill_elevation_m"], 100.0)
        self.assertEqual(basin["minimum_ground_elevation_m"], -25.0)
        self.assertIn(int(layer.lake_id[3, 4]), basin["lake_ids"])
        self.assertEqual(basin["water_level_status"],
                         "provisional_spill_level_no_water_balance")

    def test_ocean_connectivity_wraps_seam_and_needs_open_boundary(self):
        topology = CylindricalTopology(800, 500, 8, 5)
        elevation = np.full((5, 8), 100.0)
        elevation[0, 0] = -10.0
        elevation[1, 7] = -10.0
        elevation[2, 7] = -10.0
        elevation[2, 4] = -25.0
        ocean = connected_ocean(topology, elevation, 0.0)
        self.assertTrue(ocean[2, 7])
        self.assertFalse(ocean[2, 4])
        elevation[0, 0] = 100.0
        self.assertFalse(connected_ocean(topology, elevation, 0.0).any())

    def test_river_segments_follow_the_routing_graph(self):
        hydrology = self.world.hydrology
        nodes = hydrology.river_nodes
        self.assertGreater(len(hydrology.river_segments), 0)
        for expected_id, segment in enumerate(hydrology.river_segments):
            self.assertEqual(segment.id, expected_id)
            self.assertEqual(segment.cells[0], (
                nodes[segment.upstream_node_id].x_index,
                nodes[segment.upstream_node_id].y_index,
            ))
            self.assertEqual(segment.cells[-1], (
                nodes[segment.downstream_node_id].x_index,
                nodes[segment.downstream_node_id].y_index,
            ))
            for (x, y), next_cell in zip(segment.cells, segment.cells[1:]):
                self.assertEqual(
                    (int(hydrology.downstream_x[y, x]), int(hydrology.downstream_y[y, x])),
                    next_cell,
                )

    def test_rivers_do_not_cross_lake_interiors_and_are_pruned_by_order(self):
        hydrology = self.world.hydrology
        for segment in hydrology.river_segments:
            for x, y in segment.cells:
                self.assertLess(int(hydrology.lake_id[y, x]), 0)
                self.assertGreaterEqual(
                    int(hydrology.stream_order[y, x]),
                    self.world.config.hydrology.river_min_stream_order,
                )

    def test_hydrology_configuration_does_not_change_parent_layers(self):
        original = generate_world(config=small_config(909))
        changed_config = replace(
            small_config(909),
            hydrology=replace(
                small_config(909).hydrology,
                river_min_discharge_m3_s=100.0,
            ),
        )
        changed = generate_world(config=changed_config)
        np.testing.assert_array_equal(original.plate_ids, changed.plate_ids)
        np.testing.assert_allclose(original.elevation_m, changed.elevation_m)
        np.testing.assert_allclose(original.annual_precipitation_mm, changed.annual_precipitation_mm)
        self.assertLessEqual(
            len(changed.hydrology.river_segments),
            len(original.hydrology.river_segments),
        )

    def test_hydrology_queries_wrap_in_x(self):
        y = self.world.config.height_km * 0.45
        left = self.world.get_hydrology_summary(-10, y)
        right = self.world.get_hydrology_summary(self.world.config.width_km - 10, y)
        self.assertEqual(left, right)
        self.assertEqual(
            self.world.get_downstream(-10, y),
            self.world.get_downstream(self.world.config.width_km - 10, y),
        )


if __name__ == "__main__":
    unittest.main()
