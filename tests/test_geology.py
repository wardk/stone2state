import unittest
from dataclasses import replace

import numpy as np

from backend.generation import generate_world
from backend.landscape_foundation import generate_landscape_foundation
from backend.plates import PlateGeometry
from backend.randomness import derive_seed
from backend.topology import CylindricalTopology
from backend.world import (
    ClimateConfig,
    LandscapeFoundationConfig,
    SurfaceAndSoilConfig,
    TectonicsConfig,
    WorldConfig,
)


def small_config(seed: int = 5150) -> WorldConfig:
    return WorldConfig(
        width_km=2200,
        height_km=1400,
        grid_width=72,
        grid_height=44,
        seed=seed,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=10), provinces_per_plate=3, boundary_zone_width_km=180.0),
        climate=ClimateConfig(moisture_transport_iterations=20),

    )


class GeologyAndSoilTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=small_config())

    def test_geology_and_soil_are_deterministic(self):
        other = generate_world(config=small_config())
        for first, second in (
            (self.world.bedrock.province_index, other.bedrock.province_index),
            (self.world.bedrock.tectonic_zone_index, other.bedrock.tectonic_zone_index),
            (self.world.bedrock.lithology_code, other.bedrock.lithology_code),
            (self.world.surface.parent_material_code, other.surface.parent_material_code),
            (self.world.surface.deposition_index, other.surface.deposition_index),
            (self.world.soil.soil_depth_m, other.soil.soil_depth_m),
            (self.world.soil.soil_class_code, other.soil.soil_class_code),
            (self.world.soil.carbon_storage_capacity_kg_m2, other.soil.carbon_storage_capacity_kg_m2),
        ):
            np.testing.assert_array_equal(first, second)
        self.assertEqual(self.world.bedrock.tectonic_zones, other.bedrock.tectonic_zones)
        self.assertEqual(self.world.bedrock.episodes, other.bedrock.episodes)
        self.assertEqual(self.world.bedrock.provinces, other.bedrock.provinces)

    def test_foundation_exposes_bedrock_before_surface_processes(self):
        config = small_config()
        topology = CylindricalTopology(
            config.width_km, config.height_km, config.grid_width, config.grid_height,
        )
        foundation = generate_landscape_foundation(
            config.landscape_foundation, topology,
            derive_seed(config.seed, "tectonics"),
            derive_seed(config.seed, "elevation"),
            derive_seed(config.seed, "geology"),
        )
        np.testing.assert_array_equal(
            foundation.layer.bedrock.lithology_code, self.world.bedrock.lithology_code,
        )
        self.assertIs(self.world.tectonics, self.world.landscape_foundation.tectonics)
        self.assertIs(self.world.elevation, self.world.landscape_foundation.elevation)
        self.assertIs(self.world.bedrock, self.world.landscape_foundation.bedrock)
        self.assertIs(self.world.surface, self.world.surface_and_soil.surface)
        self.assertIs(self.world.soil, self.world.surface_and_soil.soil)
        self.assertFalse(hasattr(self.world, "geology"))
        self.assertFalse(hasattr(foundation.layer.bedrock, "erosion_potential"))
        self.assertFalse(hasattr(foundation.layer.bedrock, "parent_material_code"))

    def test_tectonic_zones_group_every_boundary_once(self):
        boundary_ids = [
            boundary_id
            for zone in self.world.bedrock.tectonic_zones
            for boundary_id in zone.boundary_ids
        ]
        self.assertEqual(sorted(boundary_ids), list(range(len(self.world.boundaries))))
        keys = {
            (zone.plate_a_id, zone.plate_b_id, zone.boundary_type)
            for zone in self.world.bedrock.tectonic_zones
        }
        self.assertEqual(len(keys), len(self.world.bedrock.tectonic_zones))
        self.assertTrue(all(zone.id.startswith("tz:") for zone in self.world.bedrock.tectonic_zones))

    def test_provinces_have_stable_identity_history_and_plate_ownership(self):
        geology = self.world.bedrock
        geometry = PlateGeometry(self.world.topology, self.world.plates,
                                 self.world.config.landscape_foundation.tectonics)
        self.assertEqual(
            len(geology.provinces),
            len(self.world.plates) * self.world.config.landscape_foundation.provinces_per_plate,
        )
        episode_ids = {episode.id for episode in geology.episodes}
        for province in geology.provinces:
            self.assertEqual(int(geometry.owners(province.seed_x_km, province.seed_y_km)),
                             province.plate_id)
            self.assertTrue(province.id.startswith(f"gp:{province.plate_id}:"))
            self.assertTrue(set(province.episode_ids) <= episode_ids)
        for y, x in np.ndindex(self.world.plate_ids.shape):
            province = geology.provinces[int(geology.province_index[y, x])]
            self.assertEqual(province.plate_id, int(self.world.plate_ids[y, x]))

    def test_mixed_crystalline_is_province_metadata_not_a_map_class(self):
        geology = self.world.bedrock
        self.assertNotIn("mixed_crystalline", geology.lithology_names)
        self.assertTrue(any(
            province.secondary_lithology == "mixed_crystalline"
            for province in geology.provinces
        ))

    def test_clay_is_a_continuous_property_not_a_soil_class(self):
        self.assertNotIn("clay_rich", self.world.soil.soil_class_names)
        self.assertEqual(
            self.world.soil.clay_fraction.shape,
            self.world.soil.soil_class_code.shape,
        )

    def test_surface_material_does_not_invent_marine_sediment(self):
        geology = self.world.surface
        ocean = self.world.elevation_m < self.world.config.landscape_foundation.elevation.sea_level_m
        submerged = geology.parent_material_names.index("submerged_bedrock")
        lacustrine = geology.parent_material_names.index("lacustrine_sediment")
        self.assertNotIn("marine_sediment", geology.parent_material_names)
        self.assertTrue(np.all(geology.parent_material_code[ocean] == submerged))
        self.assertTrue(np.all(geology.parent_material_code[self.world.hydrology.lake_id >= 0] == lacustrine))

    def test_soil_fields_obey_physical_ranges(self):
        soil = self.world.soil
        land = self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m
        ocean = ~land
        for field in (
            soil.soil_depth_m,
            soil.sand_fraction,
            soil.silt_fraction,
            soil.clay_fraction,
            soil.ph,
            soil.mineral_nutrient_supply,
            soil.available_water_capacity_mm,
            soil.waterlogging_fraction,
            soil.salinity,
            soil.carbon_storage_capacity_kg_m2,
        ):
            self.assertTrue(np.isfinite(field).all())
        np.testing.assert_allclose(
            soil.sand_fraction[land] + soil.silt_fraction[land] + soil.clay_fraction[land],
            1.0,
        )
        self.assertTrue(np.all((soil.ph[land] >= 3.8) & (soil.ph[land] <= 8.6)))
        self.assertTrue(np.all(soil.soil_depth_m[ocean] == 0.0))
        self.assertTrue(np.all(soil.soil_class_code[ocean] == 0))
        self.assertTrue(np.all(soil.sand_fraction[ocean] == 0.0))
        self.assertTrue(np.all(soil.ph[ocean] == 0.0))
        self.assertTrue(np.all(soil.carbon_storage_capacity_kg_m2[ocean] == 0.0))

    def test_floodplain_soil_is_fractionally_blended_and_identifiable(self):
        fraction = self.world.hydrology.geomorphic_floodplain_fraction
        floodplain = fraction > 0
        self.assertTrue(np.any(floodplain))
        # A sub-grid floodplain must not force every affected cell to the exact
        # alluvial texture end member.
        differs_from_end_member = (
            ~np.isclose(self.world.soil.sand_fraction, 0.30)
            | ~np.isclose(self.world.soil.silt_fraction, 0.48)
            | ~np.isclose(self.world.soil.clay_fraction, 0.22)
        )
        self.assertTrue(np.all(differs_from_end_member[floodplain]))
        mosaic_code = self.world.soil.soil_class_names.index("floodplain_mosaic")
        nonsaline = self.world.soil.salinity <= 0.52
        self.assertTrue(np.all(
            self.world.soil.soil_class_code[floodplain & nonsaline] == mosaic_code
        ))

    def test_outputs_have_world_scale_variety(self):
        land = self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m
        self.assertGreaterEqual(len(np.unique(self.world.bedrock.lithology_code[land])), 4)
        self.assertGreaterEqual(len(np.unique(self.world.surface.parent_material_code[land])), 3)
        self.assertGreaterEqual(len(np.unique(self.world.soil.soil_class_code[land])), 4)
        self.assertGreater(float(np.ptp(self.world.soil.soil_depth_m[land])), 0.5)
        self.assertGreater(float(np.ptp(self.world.soil.mineral_nutrient_supply[land])), 0.2)

    def test_climate_changes_soil_but_not_bedrock(self):
        original = generate_world(config=small_config(700))
        wet_config = replace(
            small_config(700),
            climate=replace(small_config(700).climate, precipitation_scale_mm=6500.0),
        )
        wetter = generate_world(config=wet_config)
        self.assertEqual(original.bedrock.provinces, wetter.bedrock.provinces)
        np.testing.assert_array_equal(original.bedrock.lithology_code, wetter.bedrock.lithology_code)
        np.testing.assert_array_equal(original.bedrock.hardness, wetter.bedrock.hardness)
        self.assertFalse(np.array_equal(original.soil.soil_depth_m, wetter.soil.soil_depth_m))

    def test_geology_and_soil_settings_do_not_change_parent_layers(self):
        original = generate_world(config=small_config(701))
        changed_config = replace(
            small_config(701),
            landscape_foundation=replace(small_config(701).landscape_foundation, provinces_per_plate=2),
            surface_and_soil=SurfaceAndSoilConfig(maximum_soil_depth_m=2.0),
        )
        changed = generate_world(config=changed_config)
        np.testing.assert_array_equal(original.plate_ids, changed.plate_ids)
        np.testing.assert_array_equal(original.elevation_m, changed.elevation_m)
        np.testing.assert_array_equal(
            original.climate.annual_precipitation_mm,
            changed.climate.annual_precipitation_mm,
        )
        np.testing.assert_array_equal(
            original.hydrology.downstream_x,
            changed.hydrology.downstream_x,
        )

    def test_geology_and_soil_queries_wrap_in_x(self):
        y = self.world.config.height_km * 0.4
        left_geology = self.world.get_geology_summary(-20, y)
        right_geology = self.world.get_geology_summary(self.world.config.width_km - 20, y)
        self.assertEqual(left_geology, right_geology)
        self.assertEqual(
            self.world.get_soil(-20, y),
            self.world.get_soil(self.world.config.width_km - 20, y),
        )


if __name__ == "__main__":
    unittest.main()
