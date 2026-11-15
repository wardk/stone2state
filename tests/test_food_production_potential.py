from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace

import numpy as np

from backend.agriculture import (
    calculate_yield, cell_food_environment, derive_land_capability_fractions,
)
from backend.export import world_to_dict
from backend.generation import generate_world
from backend.world import ClimateConfig, TectonicsConfig, TrapezoidResponse, WorldConfig


def small_config(seed: int = 97531) -> WorldConfig:
    return WorldConfig(
        width_km=2400,
        height_km=1600,
        grid_width=80,
        grid_height=52,
        seed=seed,
        landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=11)),
        climate=ClimateConfig(moisture_transport_iterations=20),
    )


class FoodProductionPotentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=small_config())

    def test_generation_is_deterministic(self):
        other = generate_world(config=small_config())
        for category, first in self.world.food_production_potential.by_category.items():
            second = other.food_production_potential.by_category[category]
            for field in first.__dataclass_fields__:
                np.testing.assert_array_equal(getattr(first, field), getattr(second, field))

    def test_configuration_is_explicit_provisional_and_validated(self):
        config = small_config()
        self.assertEqual(config.agriculture.calibration_status, "provisional")
        self.assertEqual(
            {system.id for system in config.agriculture.production_systems},
            {
                "grain", "pulses", "roots", "fruit",
                "managed_leafy_browse_forage", "browse_raised_meat",
            },
        )
        with self.assertRaises(ValueError):
            replace(
                config.agriculture.production_systems[0],
                temperature_response=TrapezoidResponse(12, 10, 20, 30),
            )

    def test_ocean_yields_are_zero(self):
        ocean = self.world.elevation_m < self.world.config.landscape_foundation.elevation.sea_level_m
        self.assertTrue(np.any(ocean))
        for potential in self.world.food_production_potential.by_category.values():
            self.assertTrue(np.all(potential.realized_yield_kg_per_ha_year[ocean] == 0.0))

    def test_land_capabilities_are_bounded_and_exhaustive(self):
        capabilities = self.world.food_production_potential.land_capability_fractions
        self.assertEqual(
            set(capabilities),
            {"cultivable_fields", "wet_ground", "marginal_upland", "orchard_ground", "unusable"},
        )
        stacked = np.stack(list(capabilities.values()))
        self.assertTrue(np.all(np.isfinite(stacked)))
        self.assertTrue(np.all((stacked >= 0.0) & (stacked <= 1.0)))
        np.testing.assert_allclose(np.sum(stacked, axis=0), 1.0)
        ocean = self.world.elevation_m < self.world.config.landscape_foundation.elevation.sea_level_m
        self.assertTrue(np.all(capabilities["unusable"][ocean] == 1.0))

    def test_seasonal_flood_exposure_is_separate_and_enters_wet_ground_by_area_time(self):
        inputs = dict(
            usable_land_fraction=1.0, slope_m_per_km=0.0,
            waterlogging_fraction=0.0, salinity=0.0, soil_depth_m=1.0,
            coarse_fragment_fraction=0.0, erosion_risk=0.0,
        )
        dry = derive_land_capability_fractions(**inputs)
        flooded = derive_land_capability_fractions(
            **inputs, seasonal_flood_exposure_fraction=0.10
        )
        self.assertEqual(float(dry["wet_ground"]), 0.0)
        self.assertAlmostEqual(float(flooded["wet_ground"]), 0.10)
        self.assertAlmostEqual(sum(float(value) for value in flooded.values()), 1.0)

        area = self.world.topology.cell_width_km * self.world.topology.cell_height_km
        y, x = np.unravel_index(
            np.argmax(self.world.hydrology.floodplain_aquatic_area_equivalent_km2),
            self.world.elevation_m.shape,
        )
        environment = cell_food_environment(
            self.world, *self.world.topology.cell_center(int(x), int(y))
        )
        self.assertAlmostEqual(
            environment.seasonal_flood_exposure_fraction,
            float(self.world.hydrology.floodplain_aquatic_area_equivalent_km2[y, x] / area),
        )

    def test_canonical_systems_use_named_land_capabilities(self):
        systems = {
            system.id: set(system.land_capability_weights)
            for system in self.world.config.agriculture.production_systems
        }
        self.assertEqual(systems["grain"], {"cultivable_fields"})
        self.assertEqual(systems["pulses"], {"cultivable_fields"})
        self.assertEqual(systems["roots"], {"cultivable_fields", "wet_ground"})
        self.assertEqual(systems["fruit"], {"orchard_ground"})
        self.assertEqual(systems["managed_leafy_browse_forage"], {"marginal_upland"})
        self.assertEqual(systems["browse_raised_meat"], {"marginal_upland"})

    def test_yields_and_every_suitability_are_nonnegative_and_bounded(self):
        references = {
            system.id: system.reference_yield_kg_per_ha_year
            for system in self.world.config.agriculture.production_systems
        }
        for category, potential in self.world.food_production_potential.by_category.items():
            self.assertTrue(np.all(np.isfinite(potential.realized_yield_kg_per_ha_year)))
            self.assertTrue(np.all(potential.realized_yield_kg_per_ha_year >= 0.0))
            self.assertTrue(np.all(potential.realized_yield_kg_per_ha_year <= references[category]))
            factors = [
                getattr(potential, f"{name}_suitability")
                for name in self.world.food_production_potential.limiting_factor_names
            ]
            for factor in factors:
                self.assertTrue(np.all(np.isfinite(factor)))
                self.assertTrue(np.all((factor >= 0.0) & (factor <= 1.0)))
            np.testing.assert_allclose(
                potential.realized_yield_kg_per_ha_year,
                references[category] * np.min(np.stack(factors), axis=0),
            )
            np.testing.assert_array_equal(
                potential.limiting_factor_code,
                np.argmin(np.stack(factors), axis=0),
            )

    def test_environmental_causes_have_the_documented_direction(self):
        system = self.world.config.agriculture.production_systems[0]
        potential = self.world.food_production_potential.by_category[system.id]
        land = (
            (self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m)
            & (self.world.hydrology.lake_id < 0)
        )
        np.testing.assert_allclose(
            potential.slope_suitability[land],
            np.exp(-self.world.elevation.slope_m_per_km[land] / system.slope_tolerance_m_per_km),
        )
        np.testing.assert_allclose(
            potential.waterlogging_suitability[land],
            1.0 - system.waterlogging_sensitivity * self.world.soil.waterlogging_fraction[land],
        )
        np.testing.assert_allclose(
            potential.salinity_suitability[land],
            1.0 - system.salinity_sensitivity * self.world.soil.salinity[land],
        )
        nutrient_order = np.argsort(self.world.soil.mineral_nutrient_supply[land])
        sorted_nutrients = potential.nutrient_suitability[land][nutrient_order]
        self.assertTrue(np.all(np.diff(sorted_nutrients) >= -1e-12))

    def test_queries_wrap_east_west(self):
        y = self.world.config.height_km * 0.45
        self.assertEqual(
            self.world.get_food_production_potential(-20, y),
            self.world.get_food_production_potential(self.world.config.width_km - 20, y),
        )

    def test_cell_adapter_and_scalar_yield_match_generated_raster(self):
        y, x = np.argwhere(
            self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m
        )[0]
        x_km, y_km = self.world.topology.cell_center(int(x), int(y))
        adapted = cell_food_environment(self.world, x_km, y_km)
        system = self.world.config.agriculture.production_systems[0]
        scalar = calculate_yield(adapted, system)
        raster = self.world.food_production_potential.by_category[system.id]
        self.assertEqual((adapted.x_index, adapted.y_index), (int(x), int(y)))
        self.assertAlmostEqual(
            scalar.gross_yield_kg_per_ha_year,
            float(raster.realized_yield_kg_per_ha_year[y, x]),
        )

    def test_world_carrying_capacity_query_is_deterministic_and_wraps(self):
        grain_yield = self.world.food_production_potential.by_category[
            "grain"
        ].realized_yield_kg_per_ha_year
        y, x = np.unravel_index(np.argmax(grain_yield), grain_yield.shape)
        x_km, y_km = self.world.topology.cell_center(int(x), int(y))
        arguments = (
            "species.harefolk",
            "scenario.mixed_fields",
            "technology.baseline",
        )
        first = self.world.estimate_carrying_capacity(x_km, y_km, *arguments)
        repeated = self.world.estimate_carrying_capacity(x_km, y_km, *arguments)
        wrapped = self.world.estimate_carrying_capacity(
            x_km + self.world.config.width_km, y_km, *arguments
        )
        self.assertEqual(first, repeated)
        self.assertEqual(first, wrapped)
        self.assertEqual((first.cell.x_index, first.cell.y_index), (int(x), int(y)))
        self.assertGreater(first.food_supported_population_people, 0.0)

    def test_world_carrying_capacity_query_reports_ocean_as_unsupported(self):
        y, x = np.argwhere(
            self.world.elevation_m < self.world.config.landscape_foundation.elevation.sea_level_m
        )[0]
        x_km, y_km = self.world.topology.cell_center(int(x), int(y))
        result = self.world.estimate_carrying_capacity(
            x_km,
            y_km,
            "species.harefolk",
            "scenario.mixed_fields",
            "technology.baseline",
        )
        self.assertEqual(result.food_supported_population_people, 0.0)
        self.assertEqual(result.food_supported_density_people_per_land_km2, 0.0)
        self.assertEqual(result.warnings[0].code, "unsupported_environment")

    def test_world_carrying_capacity_query_rejects_unknown_catalog_ids(self):
        valid = (
            "species.harefolk",
            "scenario.mixed_fields",
            "technology.baseline",
        )
        for index, invalid in enumerate(
            ("species.unknown", "scenario.unknown", "technology.unknown")
        ):
            arguments = list(valid)
            arguments[index] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.world.estimate_carrying_capacity(0.0, 0.0, *arguments)

    def test_export_matches_layer(self):
        data = world_to_dict(self.world)
        category = "roots"
        x, y = 7, 3
        index = y * self.world.config.grid_width + x
        potential = self.world.food_production_potential.by_category[category]
        self.assertEqual(
            data["cell_columns"][f"{category}_food_potential_yield_kg_per_ha_year"][index],
            round(float(potential.realized_yield_kg_per_ha_year[y, x]), 2),
        )
        self.assertEqual(
            data["cell_columns"][f"{category}_food_potential_limiting_factor_code"][index],
            int(potential.limiting_factor_code[y, x]),
        )
        for name, values in self.world.food_production_potential.land_capability_fractions.items():
            self.assertEqual(
                data["cell_columns"][f"land_capability_{name}_fraction"][index],
                round(float(values[y, x]), 4),
            )

    def test_agriculture_configuration_cannot_change_earlier_layers(self):
        original_config = small_config(1234)
        first_system = original_config.agriculture.production_systems[0]
        changed_agriculture = replace(
            original_config.agriculture,
            production_systems=(
                replace(first_system, reference_yield_kg_per_ha_year=first_system.reference_yield_kg_per_ha_year * 2),
                *original_config.agriculture.production_systems[1:],
            ),
        )
        original = generate_world(config=original_config)
        changed = generate_world(config=replace(original_config, agriculture=changed_agriculture))
        np.testing.assert_array_equal(original.elevation_m, changed.elevation_m)
        np.testing.assert_array_equal(original.climate.annual_temperature_c, changed.climate.annual_temperature_c)
        np.testing.assert_array_equal(original.hydrology.downstream_x, changed.hydrology.downstream_x)
        np.testing.assert_array_equal(original.bedrock.lithology_code, changed.bedrock.lithology_code)
        np.testing.assert_array_equal(original.soil.soil_class_code, changed.soil.soil_class_code)
        np.testing.assert_array_equal(original.vegetation.biome_code, changed.vegetation.biome_code)
        np.testing.assert_allclose(
            changed.food_production_potential.by_category[first_system.id].realized_yield_kg_per_ha_year,
            original.food_production_potential.by_category[first_system.id].realized_yield_kg_per_ha_year * 2,
        )
        grain_yield = original.food_production_potential.by_category[
            "grain"
        ].realized_yield_kg_per_ha_year
        y, x = np.unravel_index(np.argmax(grain_yield), grain_yield.shape)
        x_km, y_km = original.topology.cell_center(int(x), int(y))
        arguments = (
            "species.harefolk",
            "scenario.grain_monoculture",
            "technology.baseline",
        )
        original_capacity = original.estimate_carrying_capacity(x_km, y_km, *arguments)
        changed_capacity = changed.estimate_carrying_capacity(x_km, y_km, *arguments)
        self.assertAlmostEqual(
            changed_capacity.food_supported_population_people,
            original_capacity.food_supported_population_people * 2,
        )


if __name__ == "__main__":
    unittest.main()
