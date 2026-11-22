from types import SimpleNamespace
import unittest

import numpy as np

from backend.landscape_foundation import LITHOLOGY
from backend.tile_soil import (
    _local_temperature, _local_waterlogging, _refine_soil_index, _refine_texture, _stream_distance,
    _volcanic_cover, generate_soil_tile,
)


class VolcanicContactTests(unittest.TestCase):
    def test_contact_can_cross_the_wrapped_parent_edge_in_both_directions(self):
        size = 25
        basalt = LITHOLOGY["mafic_volcanic"]
        granite = LITHOLOGY["felsic_intrusive"]
        lithology = np.array([[granite, granite, basalt, basalt]])
        noise = np.broadcast_to(np.linspace(0.1, 0.9, size)[:, None], (size, size))

        west = _volcanic_cover(lithology, 3, 0, size, noise)
        east = _volcanic_cover(lithology, 0, 0, size, noise)

        self.assertTrue(np.all(west[:, size // 2]))
        self.assertFalse(np.any(east[:, size // 2]))
        self.assertTrue(east[0, 0])
        self.assertFalse(west[-1, -1])
        self.assertLess(np.count_nonzero(west[:, -1] != east[:, 0]), 5)

    def test_uniform_parent_rock_has_no_invented_contacts(self):
        size = 25
        noise = np.linspace(0, 1, size * size).reshape(size, size)
        basalt = np.full((3, 3), LITHOLOGY["mafic_volcanic"])
        granite = np.full((3, 3), LITHOLOGY["felsic_intrusive"])

        self.assertTrue(_volcanic_cover(basalt, 1, 1, size, noise).all())
        self.assertFalse(_volcanic_cover(granite, 1, 1, size, noise).any())


class CalcareousContactTests(unittest.TestCase):
    def test_soil_class_contact_crosses_the_wrapped_edge(self):
        size = 25
        shape = (size, size)
        parent_field = np.ones((1, 4))
        parent = SimpleNamespace(
            topology=SimpleNamespace(grid_width=4),
            config={"seed": 54321, "hydrology": {"season_duration_days": [91, 91, 91, 92]},
                    "surface_and_soil": {"maximum_soil_depth_m": 4.0}},
            soil_refinement=SimpleNamespace(
                lithology_code=np.full((1, 4), LITHOLOGY["felsic_intrusive"]),
                carbonate_fraction=np.array([[0.1, 0.1, 0.9, 0.9]]),
                chemical_weatherability=parent_field, bedrock_hardness=parent_field,
                fracture_permeability=parent_field, base_cation_supply=parent_field,
                clay_yield=parent_field, annual_precipitation_mm=800 * parent_field,
                soil_depth_m=parent_field),
        )
        water = np.zeros(shape, dtype=bool)
        water[0, :] = True
        discharge = np.zeros(shape)
        discharge[-2, :] = 8.0

        def soil_classes(x):
            tile = SimpleNamespace(
                parent=(x, 0), size=size, surface_m=np.zeros(shape), is_water=water,
                discharge_m3_s=discharge, interface=SimpleNamespace(corners={}),
                receiver=np.full(shape, -1), drainage_level_m=np.zeros(shape),
            )
            return generate_soil_tile(parent, tile).soil_class_code

        west, east = soil_classes(3), soil_classes(0)
        for classes, interior in ((west, 7), (east, 11)):
            self.assertTrue(np.all(classes[1:-4, size // 2] == interior))
            self.assertTrue(np.all(classes[0] == 0))
            self.assertTrue(np.all(classes[-4:] == 12))
        self.assertIn(11, west[1:-4, -1])
        self.assertIn(7, east[1:-4, 0])


class TextureContactTests(unittest.TestCase):
    def test_texture_blends_across_the_wrapped_edge(self):
        size = 25
        sandy = LITHOLOGY["felsic_intrusive"]
        mixed = LITHOLOGY["carbonate_sedimentary"]
        lithology = np.array([[mixed, mixed, sandy, sandy]])
        east_noise = np.broadcast_to(np.linspace(0.1, 0.9, size)[:, None], (size, size))
        south_noise = np.full((size, size), 0.5)

        west = np.array(_refine_texture(lithology, 3, 0, size, east_noise, south_noise))
        east = np.array(_refine_texture(lithology, 0, 0, size, east_noise, south_noise))

        np.testing.assert_allclose(west.sum(axis=0), 1.0)
        np.testing.assert_allclose(east.sum(axis=0), 1.0)
        self.assertAlmostEqual(west[0, 12, 12], 0.62)
        self.assertAlmostEqual(east[0, 12, 12], 0.28)
        self.assertTrue(np.all((0.28 < west[0, :, -1]) & (west[0, :, -1] < 0.62)))
        self.assertGreater(np.ptp(west[0, :, -1]), 0.1)
        np.testing.assert_allclose(west[:, :, -1] - east[:, :, 0],
                                   np.broadcast_to([[0.34 / size], [-0.23 / size],
                                                    [-0.11 / size]], (3, size)))


class LocalTemperatureTests(unittest.TestCase):
    def test_coastal_relief_keeps_the_parent_mean_and_shared_edge(self):
        values = np.array([[12.0, 15.0, 21.0]])
        parent = SimpleNamespace(elevation=SimpleNamespace(elevation_m=np.array([[1100., 900., 0.]])))
        ground = np.full((25, 25), 950.0)
        coast = ground.copy()
        coast[8:17, 8:14] = 250.0
        water = np.zeros_like(ground, dtype=bool)
        water[:, -2:] = True
        inland = SimpleNamespace(parent=(0, 0), size=25, surface_m=ground,
                                 is_water=np.zeros_like(water))
        shore = SimpleNamespace(parent=(1, 0), size=25, surface_m=coast, is_water=water)

        inland_temperature = _local_temperature(parent, inland, values, 6.0)
        shore_temperature = _local_temperature(parent, shore, values, 6.0)

        self.assertAlmostEqual(float(shore_temperature[~water].mean()), 15.0)
        self.assertAlmostEqual(float(inland_temperature.mean()), 12.0)
        np.testing.assert_allclose(inland_temperature[:, -1], shore_temperature[:, 0])
        self.assertGreater(shore_temperature[12, 13], shore_temperature[12, 7])


class NutrientBoundaryTests(unittest.TestCase):
    def test_shared_edges_with_different_parent_indices_and_local_soils(self):
        values = np.array([[0.8, 0.5, 0.7], [0.75, 0.55, 0.65]])
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(mineral_nutrient_supply=values))
        dry = np.ones((25, 25), dtype=bool)
        dry[10:13, 10:13] = False
        raw = np.full(dry.shape, 0.5)
        raw[15:18, 15:18] += 0.1

        field = "mineral_nutrient_supply"
        west = _refine_soil_index(parent, field, 2, 0, dry, raw)
        east = _refine_soil_index(parent, field, 0, 0, dry, raw.T[::-1])
        south = _refine_soil_index(parent, field, 0, 1, dry, raw)

        np.testing.assert_allclose(west[:, -1], east[:, 0])
        np.testing.assert_allclose(east[-1], south[0])
        self.assertAlmostEqual(float(np.mean(west[dry])), 0.7, places=10)
        self.assertAlmostEqual(float(np.mean(east[dry])), 0.8, places=10)
        self.assertTrue(np.all(west[~dry] == 0))
        flat = _refine_soil_index(parent, field, 2, 0, dry, np.full(dry.shape, 0.5))
        self.assertGreater(west[16, 16], flat[16, 16])


class WaterloggingBoundaryTests(unittest.TestCase):
    def test_shared_edge_with_different_parent_wetness_and_drainage(self):
        values = np.tile([0.55, 0.55, 0.28, 0.28], (3, 1))
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(waterlogging_fraction=values))
        tile = SimpleNamespace(size=25)
        dry = np.ones((25, 25), dtype=bool)
        cells = np.ones(dry.shape)
        convergence = np.zeros(dry.shape)
        convergence[12, 12] = 1.0

        def refine(x, slope):
            return _local_waterlogging(parent, tile, x, 1, dry, 1600 * cells,
                                       slope * cells, 30 * cells, 10 * cells, convergence)

        wet, drained = refine(1, 1), refine(2, 8)
        np.testing.assert_allclose(wet[:, -1], drained[:, 0])
        self.assertAlmostEqual(float(np.mean(wet)), 0.55, places=10)
        self.assertAlmostEqual(float(np.mean(drained)), 0.28, places=10)
        self.assertGreater(wet[12, 12], wet[11, 12])


class StreamDistanceTests(unittest.TestCase):
    def test_diagonal_portal_influences_the_other_two_corner_tiles(self):
        size = 25
        link = SimpleNamespace(source_cell=(size - 1, size - 1), receiver_cell=(0, 0),
                               seasonal_volume_m3=(50_000_000.0,) * 4)
        parent = SimpleNamespace(config=SimpleNamespace(
            hydrology=SimpleNamespace(season_duration_days=(91, 91, 91, 92))))
        corners = {name: SimpleNamespace(links=(link,) if name == "sw" else ())
                   for name in ("nw", "ne", "sw", "se")}
        tile = SimpleNamespace(size=size, is_stream=np.zeros((size, size), dtype=bool),
                               interface=SimpleNamespace(corners=corners))

        distance = _stream_distance(parent, tile)

        self.assertAlmostEqual(distance[-1, 0], 1.0)
        self.assertAlmostEqual(distance[-1, 1], np.sqrt(2.0))
        self.assertGreater(distance[0, 0], 2.5)
        self.assertAlmostEqual(_stream_distance(parent, tile, 5.0)[-1, 0], 1.0)

    def test_small_diagonal_link_does_not_create_a_stream_halo(self):
        size = 25
        link = SimpleNamespace(source_cell=(size - 1, size - 1), receiver_cell=(0, 0),
                               seasonal_volume_m3=(1.0,) * 4)
        parent = SimpleNamespace(config=SimpleNamespace(
            hydrology=SimpleNamespace(season_duration_days=(91, 91, 91, 92))))
        corners = {name: SimpleNamespace(links=(link,) if name == "sw" else ())
                   for name in ("nw", "ne", "sw", "se")}
        tile = SimpleNamespace(size=size, is_stream=np.zeros((size, size), dtype=bool),
                               interface=SimpleNamespace(corners=corners))

        self.assertTrue(np.isinf(_stream_distance(parent, tile)).all())


if __name__ == "__main__":
    unittest.main()
