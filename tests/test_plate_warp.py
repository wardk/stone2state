import unittest

import numpy as np

from backend.plates import PlateGeometry, assign_cells, create_plate_seeds, detect_boundaries
from backend.compare_plate_warp import components
from backend.topology import CylindricalTopology
from backend.world import TectonicsConfig


class PlateWarpTests(unittest.TestCase):
    def setUp(self):
        self.topology = CylindricalTopology(8000, 5000, 320, 200)
        self.config = TectonicsConfig()
        self.plates = create_plate_seeds(self.config, self.topology, np.random.default_rng(42))
        self.geometry = PlateGeometry(self.topology, self.plates, self.config)

    def test_zero_strength_preserves_nearest_seed_ownership(self):
        xs, ys = np.meshgrid(np.arange(12.5, 8000, 25), np.arange(12.5, 5000, 25))
        distances = [self.topology.delta_x(p.seed_x_km, xs) ** 2
                     + (ys - p.seed_y_km) ** 2 for p in self.plates]
        expected = np.argmin(distances, axis=0)
        np.testing.assert_array_equal(expected, assign_cells(
            self.topology, self.plates, TectonicsConfig(plate_warp_strength=0)))
        self.assertGreater(np.count_nonzero(expected != assign_cells(
            self.topology, self.plates, self.config)), 1000)

    def test_continuous_queries_wrap_and_keep_seed_ownership(self):
        for p in self.plates:
            self.assertEqual(int(self.geometry.owners(p.seed_x_km, p.seed_y_km)), p.id)
        for y in np.linspace(0, 5000, 31):
            for x in (-10, 0, 10, 7990):
                np.testing.assert_allclose(self.geometry.coordinates(x, y),
                                           self.geometry.coordinates(x + 8000, y), atol=1e-10)
                self.assertEqual(self.geometry.owners(x, y), self.geometry.owners(x + 8000, y))
            for edge in (0, 5000):
                self.assertAlmostEqual(float(self.geometry.coordinates(y, edge)[1]), edge)

    def test_boundary_normals_match_continuous_distance_gradient(self):
        ids = assign_cells(self.topology, self.plates, self.config)
        boundaries = detect_boundaries(self.topology, ids, self.plates, self.config)
        for b in boundaries[::17]:
            def difference(x, y):
                u, v = self.geometry.coordinates(x, y)
                a, c = self.geometry.sites[b.plate_a], self.geometry.sites[b.plate_b]
                return (self.topology.delta_x(a[0], u) ** 2 + (v - a[1]) ** 2
                        - self.topology.delta_x(c[0], u) ** 2 - (v - c[1]) ** 2)
            step = 0.001
            gradient = np.array([
                difference(b.x_km + step, b.y_km) - difference(b.x_km - step, b.y_km),
                difference(b.x_km, b.y_km + step) - difference(b.x_km, b.y_km - step)])
            gradient /= np.linalg.norm(gradient)
            np.testing.assert_allclose(gradient, [b.normal_x, b.normal_y], atol=1e-6)

    def test_ownership_does_not_depend_on_raster_resolution(self):
        fine = assign_cells(self.topology, self.plates, self.config)
        coarse = CylindricalTopology(8000, 5000, 64, 40)
        np.testing.assert_array_equal(fine[2::5, 2::5], assign_cells(coarse, self.plates, self.config))

    def test_representative_seeds_retain_plates_without_large_detached_fragments(self):
        for seed in (54321, 42, 7):
            plates = create_plate_seeds(self.config, self.topology, np.random.default_rng(seed))
            sizes = components(assign_cells(self.topology, plates, self.config))
            self.assertEqual(len(sizes), self.config.plate_count)
            for parts in sizes.values():
                self.assertLessEqual(sum(parts) - max(parts), 1)

    def test_warp_limits_reject_nonfinite_or_excessive_strength(self):
        for value in (-0.01, 0.26, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                TectonicsConfig(plate_warp_strength=value).validate()


if __name__ == "__main__":
    unittest.main()
