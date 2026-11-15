from backend.world import LandscapeFoundationConfig
import unittest
from dataclasses import replace

import numpy as np

from backend.fishing import build_world_fishing_access, fishing_entitlement_arrays
from backend.export import world_to_dict
from backend.food_catalog import REFERENCE_PORTFOLIOS
from backend.generation import generate_world
from backend.resource_potential import DEFAULT_RESOURCE_DEFINITIONS, ResourcePotentialConfig, _smooth_periodic_noise
from backend.world import ClimateConfig, TectonicsConfig, WorldConfig


class ResourcePotentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = WorldConfig(
            width_km=1200, height_km=750, grid_width=48, grid_height=30, seed=91827,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=8)),
            climate=ClimateConfig(moisture_transport_iterations=10),
        )
        cls.world = generate_world(config=cls.config)

    def test_contract_contains_every_required_resource(self):
        expected = {item.id for item in DEFAULT_RESOURCE_DEFINITIONS}
        self.assertEqual(set(self.world.resource_potential.by_resource), expected)
        self.assertEqual(self.world.resource_potential.package_version, "1.2.0")
        self.assertEqual(self.world.resource_potential.calibration_status, "provisional")

    def test_fields_are_bounded_finite_and_terrestrial_domains_are_zero_at_sea(self):
        layer = self.world.resource_potential
        ocean = self.world.elevation_m < self.config.landscape_foundation.elevation.sea_level_m
        for resource_id, values in layer.by_resource.items():
            self.assertEqual(values.shape, ocean.shape, resource_id)
            self.assertTrue(np.all(np.isfinite(values)), resource_id)
            self.assertTrue(np.all((values >= 0) & (values <= 1)), resource_id)
            if layer.definitions[resource_id].spatial_domain == "terrestrial":
                self.assertTrue(np.all(values[ocean] == 0), resource_id)

    def test_determinism_query_wrapping_and_stable_formations(self):
        again = generate_world(config=self.config)
        for resource_id, values in self.world.resource_potential.by_resource.items():
            np.testing.assert_array_equal(values, again.resource_potential.by_resource[resource_id])
        self.assertEqual(
            [item.id for item in self.world.resource_potential.exceptional_formations],
            [item.id for item in again.resource_potential.exceptional_formations],
        )
        y = self.config.height_km * .4
        left = self.world.get_resource_potential(25, y, "iron")
        wrapped = self.world.get_resource_potential(self.config.width_km + 25, y, "iron")
        self.assertEqual(left["potential"], wrapped["potential"])
        self.assertTrue(left["strongest_positive_contributors"])
        self.assertTrue(left["natural_accessibility"])

    def test_resource_configuration_changes_population_but_not_upstream(self):
        changed = replace(
            self.config,
            resource_potential=replace(self.config.resource_potential, regional_variation_strength=.75),
        )
        other = generate_world(config=changed)
        np.testing.assert_array_equal(self.world.elevation_m, other.elevation_m)
        np.testing.assert_array_equal(self.world.vegetation.potential_biomass_kg_m2, other.vegetation.potential_biomass_kg_m2)
        # Fuelwood carries regional variation, and population geography reads it.
        self.assertFalse(np.array_equal(
            self.world.population_geography.support.concentrated_population_potential,
            other.population_geography.support.concentrated_population_potential,
        ))

    def test_population_geography_reads_resource_owned_fields(self):
        resources = self.world.resource_potential
        population = self.world.population_geography
        config = self.config.population_geography
        np.testing.assert_array_equal(population.support.fuel_availability, resources.by_resource["fuelwood"])
        np.testing.assert_allclose(
            population.support.aquatic_food_people,
            resources.aquatic_edible_food_kg_year
            / REFERENCE_PORTFOLIOS[config.reference_portfolio_id].annual_food_equivalent_kg_per_person,
        )
        expected_navigable = (
            (resources.by_resource["navigability"] >= config.navigable_water_threshold)
            | (self.world.hydrology.lake_id >= 0)
        )
        np.testing.assert_array_equal(population.movement.navigable_water, expected_navigable)
        for candidate in population.candidates:
            y, x = candidate.y_index, candidate.x_index
            self.assertEqual(candidate.sheltered_harbour_score, float(resources.by_resource["sheltered_harbour"][y, x]))
            self.assertEqual(candidate.estuarine_access_score, float(resources.by_resource["estuarine_access"][y, x]))

    def test_aquatic_food_is_the_conserved_edible_catch(self):
        access = build_world_fishing_access(self.world)
        total = sum(fishing_entitlement_arrays(self.world, access).values())
        np.testing.assert_allclose(self.world.resource_potential.aquatic_edible_food_kg_year, total * 0.78)

    def test_resource_attraction_pulls_candidate_centres(self):
        # Keep this selection-sensitive fixture's original geography. Curvature
        # can leave the same centres optimal under both attraction settings.
        config = replace(self.config, landscape_foundation=replace(
            self.config.landscape_foundation, tectonics=replace(
                self.config.landscape_foundation.tectonics, plate_warp_strength=0)))
        baseline = generate_world(config=config)
        base = baseline.population_geography.candidates
        salt = baseline.resource_potential.by_resource["salt"]
        pulled = generate_world(config=replace(
            config,
            population_geography=replace(config.population_geography, resource_attraction_weights={"salt": 6.0}),
        ))
        np.testing.assert_array_equal(
            baseline.population_geography.support.conservative_support_people,
            pulled.population_geography.support.conservative_support_people,
        )
        mean_salt = lambda candidates: float(np.mean([salt[c.y_index, c.x_index] for c in candidates]))
        self.assertGreater(mean_salt(pulled.population_geography.candidates), mean_salt(base))

    def test_unknown_attraction_resource_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown resource"):
            generate_world(config=replace(
                self.config,
                population_geography=replace(self.config.population_geography, resource_attraction_weights={"mithril": 1.0}),
            ))

    def test_fishery_reuses_conserved_entitlements(self):
        access = build_world_fishing_access(self.world)
        entitlements = fishing_entitlement_arrays(self.world, access)
        total = sum(entitlements.values())
        fish = self.world.resource_potential.by_resource["fishery"]
        self.assertTrue(np.all(fish[total == 0] == 0))
        self.assertTrue(np.all(fish[total > 0] > 0))

    def test_arable_and_orchard_reuse_food_and_land_layers(self):
        food = self.world.food_production_potential
        references = {item.id: item.reference_yield_kg_per_ha_year for item in self.config.agriculture.production_systems}
        normalized = {
            key: np.clip(value.realized_yield_kg_per_ha_year / references[key], 0, 1)
            for key, value in food.by_category.items()
        }
        expected_arable = food.land_capability_fractions["cultivable_fields"] * np.maximum.reduce(
            (normalized["grain"], normalized["pulses"], normalized["roots"])
        )
        expected_orchard = food.land_capability_fractions["orchard_ground"] * normalized["fruit"]
        np.testing.assert_allclose(self.world.resource_potential.by_resource["arable"], expected_arable)
        np.testing.assert_allclose(self.world.resource_potential.by_resource["orchard"], expected_orchard)

    def test_export_contract_matches_layer_and_atlas(self):
        data = world_to_dict(self.world)
        contract = data["resource_potential"]
        self.assertEqual(contract["package_version"], self.world.resource_potential.package_version)
        self.assertEqual(set(contract["definitions"]), set(self.world.resource_potential.by_resource))
        atlas_fields = {node["output_field"] for node in data["model_atlas"]["nodes"]}
        for resource_id, values in self.world.resource_potential.by_resource.items():
            field = f"resource_potential_{resource_id}"
            self.assertIn(field, atlas_fields)
            self.assertEqual(len(data["cell_columns"][field]), values.size)
            self.assertEqual(data["cell_columns"][field][17], round(float(values.ravel()[17]), 4))

    def test_physical_mechanisms_have_expected_direction(self):
        land = self.world.elevation_m >= self.config.landscape_foundation.elevation.sea_level_m
        carbonate = self.world.bedrock.carbonate_fraction[land]
        lime = self.world.resource_potential.by_resource["lime_material"][land]
        silica = self.world.bedrock.silica_fraction[land]
        glass = self.world.resource_potential.by_resource["glass_silica"][land]
        tree = self.world.vegetation.tree_cover_fraction[land]
        timber = self.world.resource_potential.by_resource["construction_timber"][land]
        self.assertGreater(np.corrcoef(carbonate, lime)[0, 1], .65)
        self.assertGreater(np.corrcoef(silica, glass)[0, 1], .25)
        self.assertGreater(np.corrcoef(tree, timber)[0, 1], .65)

    def test_smooth_variation_wraps_without_cell_speckle(self):
        noise = _smooth_periodic_noise((30, 48), 8, 1234)
        adjacent = np.abs(noise - np.roll(noise, 1, axis=1))
        self.assertLess(float(np.percentile(adjacent, 95)), .25)
        seam = np.abs(noise[:, 0] - noise[:, -1])
        self.assertLess(float(np.percentile(seam, 95)), .25)

    def test_exceptional_formations_are_sparse_and_have_refinement_identity(self):
        formations = self.world.resource_potential.exceptional_formations
        self.assertGreater(len(formations), 0)
        self.assertLessEqual(len(formations), 3 * 9)
        self.assertEqual(len({item.id for item in formations}), len(formations))
        self.assertTrue(all(item.refinement_seed >= 0 for item in formations))


if __name__ == "__main__":
    unittest.main()
