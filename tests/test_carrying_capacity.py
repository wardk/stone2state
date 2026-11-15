import unittest
from dataclasses import asdict, replace
import json

from backend.agriculture import calculate_yield
from backend.carrying_capacity import estimate_carrying_capacity
from backend.food import (
    CellFoodEnvironment,
    FoodCategory,
    ProductionScenario,
    ProductionSystem,
    SpeciesProfile,
    TechnologyPackage,
)
from backend.world import TrapezoidResponse


def environment(cell_area_km2=2.0):
    return CellFoodEnvironment(
        x_index=3,
        y_index=4,
        cell_area_km2=cell_area_km2,
        usable_land_fraction=1.0,
        annual_temperature_c=20.0,
        growing_season_fraction=1.0,
        moisture_availability=0.5,
        mineral_nutrient_supply=1.0,
        slope_m_per_km=0.0,
        waterlogging_fraction=0.0,
        salinity=0.0,
    )


def system(food_id="food.test"):
    response = TrapezoidResponse(0.0, 10.0, 30.0, 40.0)
    moisture = TrapezoidResponse(0.0, 0.25, 0.75, 1.0)
    return ProductionSystem(
        id="system.test",
        name="Test production",
        output_food_id=food_id,
        reference_yield_kg_per_ha_year=1000.0,
        edible_fraction=0.8,
        temperature_response=response,
        required_growing_season_fraction=1.0,
        moisture_response=moisture,
        nutrient_response_floor=0.25,
        slope_tolerance_m_per_km=100.0,
        waterlogging_sensitivity=1.0,
        salinity_sensitivity=1.0,
        processing_survival=0.9,
        storage_survival=0.5,
        labor_hours_per_ha_year=10.0,
    )


def food(animal=False):
    return FoodCategory(
        id="food.test",
        name="Test food",
        energy_kcal_per_edible_kg=1000.0,
        protein_kg_per_edible_kg=0.1,
        fat_kg_per_edible_kg=0.05,
        fibre_kg_per_edible_kg=0.02,
        is_animal_derived=animal,
    )


def species(digestibility=0.5, animal_protein=0.0):
    return SpeciesProfile(
        id="species.test",
        name="Test species",
        energy_requirement_kcal_per_day=1000.0,
        protein_requirement_g_per_day=10.0,
        fat_requirement_g_per_day=0.0,
        fibre_requirement_g_per_day=0.0,
        animal_derived_protein_requirement_g_per_day=animal_protein,
        food_digestibility={"food.test": digestibility},
    )


def scenario(allocation=0.5):
    return ProductionScenario(
        id="scenario.test",
        name="Test scenario",
        land_allocation_fraction={"system.test": allocation},
    )


def technology(storage_multiplier=1.0):
    return TechnologyPackage(
        id="technology.test",
        name="Test technology",
        yield_multiplier_by_system={"system.test": 1.0},
        processing_survival_multiplier=1.0,
        storage_survival_multiplier=storage_multiplier,
        labor_multiplier_by_system={"system.test": 1.0},
    )


def estimate(
    *,
    allocation=0.5,
    digestibility=0.5,
    animal=False,
    animal_protein=0.0,
    usable_environment=None,
    storage_multiplier=1.0,
):
    configured_food = food(animal)
    configured_system = system()
    return estimate_carrying_capacity(
        usable_environment or environment(),
        species(digestibility, animal_protein),
        scenario(allocation),
        technology(storage_multiplier),
        {configured_food.id: configured_food},
        {configured_system.id: configured_system},
    )


class FoodContractTests(unittest.TestCase):
    def test_zero_optional_requirement_is_valid_and_zero_energy_is_not(self):
        self.assertEqual(species().fat_requirement_g_per_day, 0.0)
        with self.assertRaises(ValueError):
            SpeciesProfile(
                "species.invalid", "Invalid", 0.0, 10.0, 0.0, 0.0, 0.0,
                {"food.test": 1.0},
            )

    def test_catalog_mappings_are_detached_and_immutable(self):
        source = {"food.test": 0.5}
        profile = SpeciesProfile(
            "species.test", "Test", 1000.0, 10.0, 0.0, 0.0, 0.0, source
        )
        source["food.test"] = 0.9
        self.assertEqual(profile.food_digestibility["food.test"], 0.5)
        with self.assertRaises(TypeError):
            profile.food_digestibility["food.test"] = 0.7

    def test_overallocated_scenario_is_rejected(self):
        with self.assertRaises(ValueError):
            ProductionScenario("scenario.bad", "Bad", {"a": 0.6, "b": 0.5})


class CarryingCapacityTests(unittest.TestCase):
    def test_hand_calculated_single_food_fixture(self):
        result = estimate()
        item = result.production_breakdown[0]
        self.assertAlmostEqual(item.allocated_area_ha, 100.0)
        self.assertAlmostEqual(item.gross_food_kg_per_year, 100_000.0)
        self.assertAlmostEqual(item.edible_food_kg_per_year, 36_000.0)
        self.assertAlmostEqual(item.total_lost_mass_kg_per_year, 64_000.0)
        self.assertAlmostEqual(result.nutrient_totals.energy_kcal_per_year, 18_000_000.0)
        self.assertAlmostEqual(
            result.food_supported_population_people, 18_000_000.0 / 365_000.0
        )
        self.assertEqual(result.limiting_nutrients, ("energy",))
        self.assertIsNone(result.nutrient_capacity_people.fat_people)
        self.assertAlmostEqual(result.labor_hours_per_year, 1000.0)

    def test_doubling_allocation_doubles_output_and_capacity(self):
        first = estimate(allocation=0.25)
        second = estimate(allocation=0.5)
        self.assertAlmostEqual(
            second.production_breakdown[0].gross_food_kg_per_year,
            first.production_breakdown[0].gross_food_kg_per_year * 2,
        )
        self.assertAlmostEqual(
            second.food_supported_population_people,
            first.food_supported_population_people * 2,
        )

    def test_named_land_capability_limits_allocated_area(self):
        configured_food = food()
        configured_system = replace(
            system(), land_capability_weights={"wet_ground": 1.0}
        )
        configured_environment = replace(
            environment(),
            land_capability_fractions={
                "cultivable_fields": 0.50,
                "wet_ground": 0.20,
                "marginal_upland": 0.10,
                "orchard_ground": 0.05,
                "unusable": 0.15,
            },
        )
        result = estimate_carrying_capacity(
            configured_environment,
            species(),
            scenario(0.5),
            technology(),
            {configured_food.id: configured_food},
            {configured_system.id: configured_system},
        )
        item = result.production_breakdown[0]
        self.assertAlmostEqual(item.compatible_area_km2, 0.4)
        self.assertAlmostEqual(item.allocated_area_km2, 0.2)
        self.assertAlmostEqual(result.allocated_area_km2, 0.2)
        self.assertEqual(result.land_capability_fractions["wet_ground"], 0.2)

    def test_zero_digestibility_contributes_no_nutrients(self):
        result = estimate(digestibility=0.0)
        self.assertEqual(result.nutrient_totals.energy_kcal_per_year, 0.0)
        self.assertEqual(result.food_supported_population_people, 0.0)

    def test_animal_protein_is_subset_of_total_protein(self):
        result = estimate(animal=True, animal_protein=5.0)
        self.assertEqual(
            result.nutrient_totals.animal_derived_protein_kg_per_year,
            result.nutrient_totals.protein_kg_per_year,
        )
        plant_result = estimate(animal=False, animal_protein=5.0)
        self.assertEqual(plant_result.nutrient_totals.animal_derived_protein_kg_per_year, 0.0)
        self.assertIn("animal_derived_protein", plant_result.limiting_nutrients)
        self.assertEqual(plant_result.warnings[0].code, "nutritionally_infeasible")

    def test_storage_improvement_cannot_lower_capacity_or_exceed_full_survival(self):
        baseline = estimate(storage_multiplier=1.0)
        improved = estimate(storage_multiplier=3.0)
        self.assertGreaterEqual(
            improved.food_supported_population_people,
            baseline.food_supported_population_people,
        )
        self.assertEqual(
            improved.production_breakdown[0].effective_storage_survival, 1.0
        )

    def test_all_tied_environmental_factors_are_retained(self):
        calculation = calculate_yield(environment(), system())
        self.assertEqual(
            calculation.limiting_factors,
            (
                "temperature",
                "growing_season",
                "moisture",
                "nutrient",
                "slope",
                "waterlogging",
                "salinity",
            ),
        )

    def test_ocean_returns_documented_warning_and_zero_density(self):
        ocean = CellFoodEnvironment(
            x_index=0,
            y_index=0,
            cell_area_km2=2.0,
            usable_land_fraction=0.0,
            annual_temperature_c=20.0,
            growing_season_fraction=1.0,
            moisture_availability=0.5,
            mineral_nutrient_supply=1.0,
            slope_m_per_km=0.0,
            waterlogging_fraction=0.0,
            salinity=0.0,
        )
        result = estimate(usable_environment=ocean)
        self.assertEqual(result.food_supported_population_people, 0.0)
        self.assertEqual(result.food_supported_density_people_per_land_km2, 0.0)
        self.assertEqual(result.warnings[0].code, "unsupported_environment")

    def test_missing_catalog_and_digestibility_references_are_rejected(self):
        configured_system = system("food.missing")
        with self.assertRaises(ValueError):
            estimate_carrying_capacity(
                environment(), species(), scenario(), technology(),
                {"food.test": food()}, {configured_system.id: configured_system},
            )
        with self.assertRaises(ValueError):
            estimate_carrying_capacity(
                environment(),
                SpeciesProfile(
                    "species.test", "Test", 1000.0, 10.0, 0.0, 0.0, 0.0, {}
                ),
                scenario(), technology(), {"food.test": food()}, {"system.test": system()},
            )

    def test_structured_result_is_json_serializable(self):
        encoded = json.dumps(asdict(estimate()))
        self.assertIn('"food_supported_population_people"', encoded)


if __name__ == "__main__":
    unittest.main()
