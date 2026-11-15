from backend.world import LandscapeFoundationConfig
import unittest
from unittest.mock import patch

import numpy as np

from backend.elevation import generate_elevation
from backend.generation import generate_world
from backend.plates import PlateGeometry, assign_cells, detect_boundaries, generate_tectonics
from backend.randomness import derive_seed
from backend.topology import CylindricalTopology
from backend.world import Boundary, ElevationConfig, Plate, TectonicsConfig, WorldConfig


class CylindricalTopologyTests(unittest.TestCase):
    def test_default_world_uses_25_km_cells(self):
        config = WorldConfig()
        topology = CylindricalTopology(
            config.width_km,
            config.height_km,
            config.grid_width,
            config.grid_height,
        )
        self.assertEqual((config.width_km, config.height_km), (8000, 5000))
        self.assertEqual((config.grid_width, config.grid_height), (320, 200))
        self.assertEqual((topology.cell_width_km, topology.cell_height_km), (25, 25))

    def test_wrapped_distance(self):
        topology = CylindricalTopology(8000, 5000, 320, 200)
        self.assertEqual(topology.delta_x(7950, 50), 100)
        self.assertEqual(topology.distance((7950, 1000), (50, 1000)), 100)

    def test_y_does_not_wrap(self):
        topology = CylindricalTopology(8000, 5000, 320, 200)
        self.assertIsNone(topology.neighbor_cell(10, 0, 0, -1))
        self.assertEqual(topology.neighbor_cell(0, 5, -1, 0), (319, 5))

    def test_world_coordinates_and_cell_bounds_share_one_topology(self):
        topology = CylindricalTopology(8000, 5000, 320, 200)
        self.assertEqual(topology.cell_at(8000, 0), (0, 0))
        self.assertEqual(topology.cell_at(-0.01, 5000), (319, 199))
        self.assertEqual(topology.cell_at(25, 25), (1, 1))
        self.assertEqual(topology.cell_bounds(319, 199), (7975, 4975, 8000, 5000))
        with self.assertRaises(IndexError):
            topology.cell_bounds(320, 0)

    def test_plate_seed_can_own_across_seam(self):
        topology = CylindricalTopology(8000, 5000, 80, 50)
        plates = [Plate(0, 7950, 2500, 0, 0, "oceanic"), Plate(1, 4000, 2500, 0, 0, "oceanic")]
        ids = assign_cells(topology, plates)
        self.assertEqual(int(ids[25, 0]), 0)

    def test_boundary_is_detected_across_seam(self):
        topology = CylindricalTopology(8000, 5000, 4, 4)
        ids = np.zeros((4, 4), dtype=int); ids[:, 0] = 1
        plates = [Plate(0, 4000, 2500, 0, 0, "oceanic"), Plate(1, 100, 2500, 1, 0, "oceanic")]
        boundaries = detect_boundaries(topology, ids, plates)
        self.assertTrue(any(b.x_km == 0 for b in boundaries))

    def test_generation_is_deterministic(self):
        config = WorldConfig(
            grid_width=48, grid_height=30, seed=77,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
        )
        a = generate_world(config=config); b = generate_world(config=config)
        np.testing.assert_array_equal(a.plate_ids, b.plate_ids)
        np.testing.assert_allclose(a.elevation_m, b.elevation_m)
        np.testing.assert_allclose(a.terrain_detail_m, b.terrain_detail_m)
        np.testing.assert_allclose(a.annual_temperature_c, b.annual_temperature_c)
        np.testing.assert_allclose(a.annual_precipitation_mm, b.annual_precipitation_mm)

    def test_elevation_effect_wraps_without_special_edge_logic(self):
        config = WorldConfig(
            grid_width=48, grid_height=30, seed=91,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
        )
        world = generate_world(config=config)
        self.assertTrue(np.isfinite(world.elevation_m).all())
        seam_boundaries = [b for b in world.boundaries if b.x_km == 0]
        for b in seam_boundaries[:5]:
            y = min(config.grid_height - 1, int(b.y_km / world.topology.cell_height_km))
            self.assertGreaterEqual(int(world.nearest_boundary_id[y, 0]), 0)
            self.assertGreaterEqual(int(world.nearest_boundary_id[y, -1]), 0)

    def test_boundary_influence_is_bounded_instead_of_stacked(self):
        config = WorldConfig(
            grid_width=64, grid_height=40, seed=12345,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
        )
        world = generate_world(config=config)
        # One cell receives one nearest-boundary contribution, never the sum
        # of dozens of neighboring boundary segments.
        self.assertLessEqual(
            float(np.max(world.tectonic_effect_m)),
            max(
                config.landscape_foundation.elevation.convergent_strength_m,
                config.landscape_foundation.elevation.island_arc_strength_m,
            ),
        )
        self.assertGreaterEqual(float(np.min(world.tectonic_effect_m)), -1800)

    def test_elevation_components_reconcile_before_and_after_clipping(self):
        config = WorldConfig(
            grid_width=64, grid_height=40, seed=12345,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
        )
        world = generate_world(config=config)
        expected_unclipped = (
            world.base_elevation_m
            + world.tectonic_effect_m
            + world.regional_variation_m
            + world.terrain_detail_m
        )
        np.testing.assert_allclose(world.unclipped_elevation_m, expected_unclipped)
        np.testing.assert_allclose(
            world.elevation_m,
            world.unclipped_elevation_m + world.elevation_clip_adjustment_m,
        )
        self.assertLessEqual(
            float(np.max(np.abs(world.terrain_detail_m))),
            config.landscape_foundation.elevation.terrain_detail_strength_m + 1e-9,
        )
        self.assertGreater(float(np.std(world.terrain_detail_m)), 0.0)

    def test_transform_relief_does_not_alternate_cell_sign(self):
        config = WorldConfig(
            grid_width=64, grid_height=40, seed=12345,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10)),
        )
        world = generate_world(config=config)
        transform_ids = {b.id for b in world.boundaries if b.type == "transform"}
        mask = np.isin(world.nearest_boundary_id, list(transform_ids))
        self.assertTrue(np.all(world.tectonic_effect_m[mask] >= 0))

    def test_ocean_ocean_subduction_forms_separated_islands_behind_trench(self):
        # Sample a long margin: a short stretch may now be entirely submerged.
        config = WorldConfig(
            width_km=1000,
            height_km=10000,
            grid_width=40,
            grid_height=400,
            landscape_foundation=LandscapeFoundationConfig(elevation=ElevationConfig(
                regional_relief_strength_m=0,
                terrain_detail_strength_m=0,
            )),
        )
        topology = CylindricalTopology(1000, 10000, 40, 400)
        plate_ids = np.zeros((400, 40), dtype=np.int16)
        plate_ids[:, 20:] = 1
        crust = np.full((400, 40), "oceanic")
        plates = [
            Plate(0, 250, 5000, 0.5, 0, "oceanic"),
            Plate(1, 750, 5000, -0.5, 0, "oceanic"),
        ]
        boundaries = [
            Boundary(i, 0, 1, 500, (i + 0.5) * 25, 0, 1, 1, 0, "convergent")
            for i in range(400)
        ]

        layer = generate_elevation(
            config.landscape_foundation.elevation,
            topology,
            plate_ids,
            crust,
            plates,
            boundaries,
            np.random.default_rng(1),
            tectonics_config=TectonicsConfig(plate_warp_strength=0),
        )

        overriding_arc = (plate_ids == 0) & (layer.elevation_m >= config.landscape_foundation.elevation.sea_level_m)
        subducting_trench = (plate_ids == 1) & (layer.tectonic_effect_m < 0)
        self.assertTrue(np.any(overriding_arc))
        self.assertTrue(np.any(subducting_trench))
        # The plate edge remains submerged, while the offset arc contains both
        # emergent peaks and ocean gaps instead of one continuous ribbon.
        self.assertTrue(np.all(layer.elevation_m[:, 19] < config.landscape_foundation.elevation.sea_level_m))
        arc_rows = np.any(overriding_arc[:, 11:18], axis=1)
        self.assertTrue(np.any(arc_rows))
        self.assertTrue(np.any(~arc_rows))
        gaps = np.diff(np.flatnonzero(np.r_[True, arc_rows, True])) - 1
        self.assertGreater(float(np.max(gaps)) * 25, 3 * config.landscape_foundation.elevation.island_arc_spacing_km)
        self.assertLess(np.count_nonzero(arc_rows), len(arc_rows) // 3)

    def test_curved_boundary_classification_matches_local_relative_motion(self):
        config = WorldConfig(
            grid_width=80, grid_height=50, seed=12345,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=12)),
        )
        world = generate_world(config=config)
        for boundary in world.boundaries:
            a, b = world.plates[boundary.plate_a], world.plates[boundary.plate_b]
            rate = ((b.motion_x - a.motion_x) * boundary.normal_x
                    + (b.motion_y - a.motion_y) * boundary.normal_y)
            if boundary.type == "convergent":
                self.assertLess(rate, -0.16)
            elif boundary.type == "divergent":
                self.assertGreater(rate, 0.16)

    def test_layer_seeds_are_stable_and_distinct(self):
        self.assertEqual(derive_seed(77, "tectonics"), derive_seed(77, "tectonics"))
        self.assertNotEqual(derive_seed(77, "tectonics"), derive_seed(77, "elevation"))
        self.assertNotEqual(derive_seed(77, "elevation"), derive_seed(77, "climate"))
        self.assertNotEqual(derive_seed(77, "elevation"), derive_seed(78, "elevation"))

    def test_elevation_rng_is_independent_from_tectonics_rng_consumption(self):
        config = WorldConfig(
            grid_width=48, grid_height=30, seed=77,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
        )
        baseline = generate_world(config=config)

        def tectonics_with_extra_rng_consumption(config, topology, rng):
            result = generate_tectonics(config, topology, rng)
            rng.random(10_000)
            return result

        with patch("backend.landscape_foundation.generate_tectonics", side_effect=tectonics_with_extra_rng_consumption):
            changed = generate_world(config=config)

        np.testing.assert_array_equal(baseline.plate_ids, changed.plate_ids)
        np.testing.assert_allclose(baseline.regional_variation_m, changed.regional_variation_m)
        np.testing.assert_allclose(baseline.terrain_detail_m, changed.terrain_detail_m)
        np.testing.assert_allclose(baseline.elevation_m, changed.elevation_m)

    def test_layer_configs_and_results_are_explicit(self):
        config = WorldConfig(
            grid_width=48, grid_height=30,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8), elevation=ElevationConfig(regional_relief_strength_m=250)),

        )
        world = generate_world(config=config)
        self.assertEqual(world.config.landscape_foundation.tectonics.plate_count, 8)
        self.assertEqual(world.config.landscape_foundation.elevation.regional_relief_strength_m, 250)
        self.assertIs(world.plates, world.tectonics.plates)
        self.assertIs(world.elevation_m, world.elevation.elevation_m)


if __name__ == "__main__":
    unittest.main()
