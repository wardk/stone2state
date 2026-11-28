import json
import unittest
from dataclasses import asdict

from backend.carrying_capacity import estimate_carrying_capacity
from backend.food import CellFoodEnvironment
from backend.food_catalog import (
    CALIBRATION_BASIS,
    CALIBRATION_STATUS,
    FOODS,
    PRODUCTION_SYSTEMS,
    SCENARIOS,
    SPECIES,
    TECHNOLOGIES,
)
from backend.world import WorldConfig


def ideal_environment() -> CellFoodEnvironment:
    return CellFoodEnvironment(
        x_index=0,
        y_index=0,
        cell_area_km2=1.0,
        usable_land_fraction=1.0,
        annual_temperature_c=20.0,
        growing_season_fraction=1.0,
        moisture_availability=0.6,
        mineral_nutrient_supply=1.0,
        slope_m_per_km=0.0,
        waterlogging_fraction=0.0,
        salinity=0.0,
    )


def evaluate(species_id: str, scenario_id: str, technology_id: str):
    return estimate_carrying_capacity(
        ideal_environment(),
        SPECIES[species_id],
        SCENARIOS[scenario_id],
        TECHNOLOGIES[technology_id],
        FOODS,
        PRODUCTION_SYSTEMS,
    )


class CanonicalFoodCatalogTests(unittest.TestCase):
    def test_catalog_has_exact_mvp_records_and_is_marked_provisional(self):
        self.assertEqual(CALIBRATION_STATUS, "provisional")
        self.assertIn("empirical calibration is deferred", CALIBRATION_BASIS)
        self.assertEqual(
            set(FOODS),
            {
                "food.grain",
                "food.pulse",
                "food.root",
                "food.fruit",
                "food.fungus",
                "food.leafy_fibrous",
                "food.insect_biomass",
                "food.fish",
                "food.dairy",
                "food.terrestrial_meat",
            },
        )
        self.assertEqual(
            set(PRODUCTION_SYSTEMS),
            {
                "grain", "pulses", "roots", "fruit",
                "managed_leafy_browse_forage", "browse_raised_meat",
            },
        )
        self.assertEqual(
            set(SPECIES),
            {
                "species.harefolk",
                "species.pigfolk",
                "species.goatfolk",
                "species.catfolk",
                "species.otterfolk",
            },
        )
        self.assertEqual(len(SCENARIOS), 9)
        self.assertTrue({
            "scenario.grain_monoculture",
            "scenario.pulse_cultivation",
            "scenario.root_cultivation",
            "scenario.fruit_orchards",
            "scenario.managed_browse",
            "scenario.pastoral_meat",
        } <= set(SCENARIOS))
        self.assertEqual(len(TECHNOLOGIES), 2)

    def test_all_references_and_digestibility_entries_are_complete(self):
        for system_id, system in PRODUCTION_SYSTEMS.items():
            self.assertEqual(system_id, system.id)
            self.assertIn(system.output_food_id, FOODS)
        for species in SPECIES.values():
            self.assertEqual(set(species.food_digestibility), set(FOODS))
        for scenario in SCENARIOS.values():
            self.assertLessEqual(sum(scenario.land_allocation_fraction.values()), 1.0)
            self.assertTrue(set(scenario.land_allocation_fraction) <= set(PRODUCTION_SYSTEMS))
        for technology in TECHNOLOGIES.values():
            self.assertEqual(set(technology.yield_multiplier_by_system), set(PRODUCTION_SYSTEMS))
            self.assertEqual(set(technology.labor_multiplier_by_system), set(PRODUCTION_SYSTEMS))

    def test_catalog_records_are_json_serializable(self):
        data = {
            "calibration_status": CALIBRATION_STATUS,
            "foods": {key: asdict(value) for key, value in FOODS.items()},
            "production_systems": {
                key: asdict(value) for key, value in PRODUCTION_SYSTEMS.items()
            },
            "species": {key: asdict(value) for key, value in SPECIES.items()},
            "scenarios": {key: asdict(value) for key, value in SCENARIOS.items()},
            "technologies": {key: asdict(value) for key, value in TECHNOLOGIES.items()},
        }
        self.assertIn('"species.catfolk"', json.dumps(data))

    def test_world_agriculture_uses_the_canonical_production_systems(self):
        configured = WorldConfig().agriculture.production_systems
        self.assertEqual(configured, tuple(PRODUCTION_SYSTEMS.values()))

    def test_non_catfolk_are_supported_by_mixed_fields(self):
        for species_id in (
            "species.harefolk",
            "species.pigfolk",
            "species.goatfolk",
        ):
            result = evaluate(
                species_id, "scenario.mixed_fields", "technology.baseline"
            )
            self.assertGreater(result.food_supported_population_people, 0.0)
            self.assertNotIn(
                "nutritionally_infeasible", {warning.code for warning in result.warnings}
            )

    def test_goatfolk_gain_most_capacity_from_managed_browse(self):
        capacities = {
            species_id: evaluate(
                species_id, "scenario.managed_browse", "technology.baseline"
            ).food_supported_population_people
            for species_id in (
                "species.harefolk",
                "species.pigfolk",
                "species.goatfolk",
            )
        }
        self.assertGreater(capacities["species.goatfolk"], capacities["species.harefolk"])
        self.assertGreater(capacities["species.goatfolk"], capacities["species.pigfolk"])

    def test_pigfolk_have_the_highest_root_digestibility(self):
        pigfolk = SPECIES["species.pigfolk"]
        self.assertGreater(
            pigfolk.food_digestibility["food.root"],
            SPECIES["species.harefolk"].food_digestibility["food.root"],
        )
        self.assertGreater(
            pigfolk.food_digestibility["food.root"],
            SPECIES["species.goatfolk"].food_digestibility["food.root"],
        )

    def test_catfolk_are_explicitly_infeasible_under_every_plant_scenario(self):
        for scenario_id in set(SCENARIOS) - {
            "scenario.pastoral_meat",
            "scenario.mixed_fields_browse_and_meat",
        }:
            result = evaluate(
                "species.catfolk", scenario_id, "technology.baseline"
            )
            self.assertEqual(result.food_supported_population_people, 0.0)
            self.assertEqual(result.limiting_nutrients, ("animal_derived_protein",))
            self.assertIn(
                "nutritionally_infeasible", {warning.code for warning in result.warnings}
            )

    def test_otterfolk_fixture_matches_the_canonical_profile(self):
        otterfolk = SPECIES["species.otterfolk"]
        self.assertEqual(
            (
                otterfolk.energy_requirement_kcal_per_day,
                otterfolk.protein_requirement_g_per_day,
                otterfolk.fat_requirement_g_per_day,
                otterfolk.fibre_requirement_g_per_day,
                otterfolk.animal_derived_protein_requirement_g_per_day,
            ),
            (2550.0, 85.0, 58.0, 0.0, 50.0),
        )
        self.assertEqual(otterfolk.food_digestibility["food.fish"], 0.98)
        self.assertGreater(
            otterfolk.food_digestibility["food.fish"],
            otterfolk.food_digestibility["food.terrestrial_meat"],
        )

    def test_otterfolk_need_animal_food_but_are_viable_on_pastoral_meat(self):
        plant_only = evaluate(
            "species.otterfolk", "scenario.mixed_fields", "technology.baseline"
        )
        self.assertEqual(plant_only.food_supported_population_people, 0.0)
        self.assertEqual(plant_only.limiting_nutrients, ("animal_derived_protein",))

        pastoral = evaluate(
            "species.otterfolk", "scenario.pastoral_meat", "technology.baseline"
        )
        self.assertGreater(pastoral.food_supported_population_people, 0.0)

    def test_browse_to_meat_pathway_is_inefficient_but_catfolk_viable(self):
        result = evaluate(
            "species.catfolk", "scenario.pastoral_meat", "technology.baseline"
        )
        self.assertGreater(result.food_supported_population_people, 0.0)
        self.assertNotIn("animal_derived_protein", result.limiting_nutrients)
        item = result.production_breakdown[0]
        self.assertEqual(item.conversion_input_food_id, "food.leafy_fibrous")
        self.assertEqual(item.conversion_output_mass_fraction, 0.07)
        self.assertAlmostEqual(
            item.gross_food_kg_per_year,
            item.conversion_input_biomass_kg_per_year * 0.07,
        )
        self.assertGreater(item.conversion_loss_kg_per_year, item.gross_food_kg_per_year)

    def test_improved_technology_never_reduces_capacity(self):
        for species_id in SPECIES:
            for scenario_id in SCENARIOS:
                baseline = evaluate(
                    species_id, scenario_id, "technology.baseline"
                )
                improved = evaluate(
                    species_id, scenario_id, "technology.improved_preindustrial"
                )
                self.assertGreaterEqual(
                    improved.food_supported_population_people,
                    baseline.food_supported_population_people,
                )

    def test_repeated_fixture_evaluations_are_identical(self):
        first = evaluate(
            "species.harefolk", "scenario.mixed_fields", "technology.baseline"
        )
        second = evaluate(
            "species.harefolk", "scenario.mixed_fields", "technology.baseline"
        )
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
