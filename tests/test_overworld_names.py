import unittest

import numpy as np

from backend.geographic_features import _basin_kinds, _components, _water_basins, extract_geographic_features
from backend.generation import generate_world
from backend.export import world_to_dict
from backend.overworld_names import OverworldNamingContext, generate_overworld_names
from backend.topology import CylindricalTopology
from backend.surface_classes import SURFACE_LAND, SURFACE_OCEAN
from backend.world import ClimateConfig, LandscapeFoundationConfig, TectonicsConfig, WorldConfig
from worldofnames import NamingEngine


class OverworldNamingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = WorldConfig(
            grid_width=16, grid_height=10, seed=2468,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=4)),
            climate=ClimateConfig(moisture_transport_iterations=4),
        )
        cls.world = generate_world(config=config)
        cls.catalogue = extract_geographic_features(cls.world)

    def test_components_join_at_cylindrical_seam(self):
        topology = CylindricalTopology(400, 200, 4, 2)
        mask = np.array([[True, False, False, True], [False, False, False, False]])
        labels, groups = _components(mask, topology)
        self.assertEqual(len(groups), 1)
        self.assertEqual(labels[0, 0], labels[0, 3])

    def test_each_river_segment_has_one_feature(self):
        ids = {f.id for f in self.catalogue.features}
        self.assertEqual(set(self.catalogue.river_by_segment),
                         {segment.id for segment in self.world.hydrology.river_segments})
        self.assertTrue(set(self.catalogue.river_by_segment.values()) <= ids)

    def test_physical_regions_are_connected_and_separate_from_cultures(self):
        self.assertTrue(self.catalogue.region_ids)
        surface = self.world.hydrology.surface_class_code
        self.assertTrue(np.all(self.catalogue.region_index[surface != SURFACE_LAND] == -1))
        regions = [f for f in self.catalogue.features if f.kind == "region"]
        for parent in {f.parent_id for f in regions}:
            self.assertGreaterEqual(sum(f.parent_id == parent for f in regions), 2)
        for number, feature_id in enumerate(self.catalogue.region_ids):
            mask = self.catalogue.region_index == number
            _, groups = _components(mask, self.world.topology)
            self.assertEqual(len(groups), 1, feature_id)
            self.assertEqual(len(groups[0]), next(f.cell_count for f in self.catalogue.features if f.id == feature_id))
        context = OverworldNamingContext(self.world, self.catalogue)
        self.assertTrue(all(region.startswith("culture_area:") for region in context.regions()))
        self.assertFalse(any(region in context._entities for region in context.regions()))

    def test_seas_and_open_oceans_have_disjoint_footprints(self):
        sea = self.catalogue.sea_index >= 0
        ocean = self.catalogue.ocean_index >= 0
        self.assertFalse(np.any(sea & ocean))
        self.assertTrue(np.all((sea | ocean)[self.world.hydrology.surface_class_code == SURFACE_OCEAN]))

    def test_narrow_entrance_separates_a_sea_from_open_water(self):
        surface = np.full((25, 40), SURFACE_LAND, dtype=np.int8)
        surface[1:24, 1:18] = SURFACE_OCEAN
        surface[3:22, 22:39] = SURFACE_OCEAN
        surface[12:14, 18:22] = SURFACE_OCEAN
        topology = CylindricalTopology(1000, 625, 40, 25)
        ocean, groups = _components(surface == SURFACE_OCEAN, topology)
        labels, basins, _ = _water_basins(surface, np.full(surface.shape, -3000.0), topology, 625, 0)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(basins), 2)
        self.assertNotEqual(labels[10, 10], labels[10, 30])

    def test_deep_strait_makes_small_basin_a_sea(self):
        surface = np.full((50, 90), SURFACE_LAND, dtype=np.int8)
        surface[5:45, 5:35] = SURFACE_OCEAN
        surface[17:33, 56:72] = SURFACE_OCEAN
        surface[24:26, 35:56] = SURFACE_OCEAN
        topology = CylindricalTopology(9000, 5000, 90, 50)
        labels, basins, clearance = _water_basins(
            surface, np.full(surface.shape, -5000.0), topology, 10_000, 0,
        )
        kinds = _basin_kinds(labels, basins, clearance, topology, 10_000)
        self.assertEqual(len(basins), 2)
        self.assertEqual(kinds[labels[20, 20]], "ocean")
        self.assertEqual(kinds[labels[20, 60]], "sea")
        self.assertEqual(len(_components(labels == labels[20, 60], topology)[1]), 1)

    def test_separate_large_oceans_are_not_seas(self):
        surface = np.full((50, 80), SURFACE_LAND, dtype=np.int8)
        surface[:, 5:35] = SURFACE_OCEAN
        surface[:, 45:75] = SURFACE_OCEAN
        topology = CylindricalTopology(4000, 2500, 80, 50)
        ocean, groups = _components(surface == SURFACE_OCEAN, topology)
        labels, basins, clearance = _water_basins(
            surface, np.full(surface.shape, -3000.0), topology, 2500, 0,
        )
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(basins), 2)
        self.assertEqual(_basin_kinds(labels, basins, clearance, topology, 2500), ["ocean", "ocean"])

    def test_deep_ocean_basins_split_across_shallow_rises_and_wrap(self):
        topology = CylindricalTopology(2500, 1250, 100, 50)
        open_water = np.ones((50, 100), dtype=bool)
        elevation = np.full((50, 100), -2000.0)
        elevation[:, 10:35] = -5000.0
        elevation[:, 60:85] = -5000.0
        surface = np.where(open_water, SURFACE_OCEAN, SURFACE_LAND)
        labels, basins, clearance = _water_basins(surface, elevation, topology, 625, 0)
        self.assertEqual(len(basins), 2)
        self.assertEqual(_basin_kinds(labels, basins, clearance, topology, 625), ["sea", "sea"])
        self.assertNotEqual(labels[25, 20], labels[25, 70])
        self.assertEqual(labels[25, 0], labels[25, 99])
        self.assertEqual(sorted(map(len, basins)), sorted(np.bincount(labels.ravel())))
        for number in range(len(basins)):
            self.assertEqual(len(_components(labels == number, topology)[1]), 1)

    def test_uniform_global_ocean_has_no_forced_name(self):
        topology = CylindricalTopology(2500, 1250, 100, 50)
        open_water = np.ones((50, 100), dtype=bool)
        elevation = np.full((50, 100), -4000.0)
        surface = np.where(open_water, SURFACE_OCEAN, SURFACE_LAND)
        labels, basins, clearance = _water_basins(surface, elevation, topology, 625, 0)
        self.assertEqual(len(basins), 1)
        self.assertEqual(_basin_kinds(labels, basins, clearance, topology, 625), [None])
        self.assertTrue(np.all(labels == 0))

    def test_ocean_names_use_land_cultures_and_are_repeatable(self):
        context = OverworldNamingContext(self.world, self.catalogue)
        self.assertTrue(context.regions())
        self.assertTrue({context.entity(f.id).region for f in self.catalogue.features}
                        <= set(context.regions()))
        names = generate_overworld_names(self.world, self.catalogue)
        self.assertEqual(names, generate_overworld_names(self.world, self.catalogue))
        engine = NamingEngine(self.world.config.seed, context, home_region=context.regions()[0])
        ids = sorted(f.id for f in self.catalogue.features)
        reverse = {feature_id: engine.name_for(feature_id).spelling for feature_id in reversed(ids)}
        self.assertEqual(reverse, {feature_id: names["names"][feature_id]["endonym"] for feature_id in ids})

    def test_export_resolves_feature_lookups_to_names(self):
        data = world_to_dict(self.world)
        catalogue = data["geographic_features"]
        names = data["overworld_names"]["names"]
        feature_ids = {feature["id"] for feature in catalogue["features"]}
        self.assertTrue(feature_ids <= names.keys())
        settlement_ids = {site["id"] for site in data["settlement_snapshot"]["settlements"]}
        self.assertTrue(settlement_ids <= names.keys())
        self.assertTrue(all(names[site_id]["kind"] == "settlement" for site_id in settlement_ids))
        self.assertEqual(len(data["cell_columns"]["sea_feature_index"]),
                         self.world.config.grid_width * self.world.config.grid_height)
        self.assertEqual(len(data["cell_columns"]["region_feature_index"]),
                         self.world.config.grid_width * self.world.config.grid_height)
        self.assertEqual(set(catalogue["river_by_segment"].values()),
                         {feature["id"] for feature in catalogue["features"] if feature["kind"] == "river"})


if __name__ == "__main__":
    unittest.main()
