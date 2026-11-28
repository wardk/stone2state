"""Canonical MVP food fixtures.

All numerical values in this module are provisional mechanism-testing data, not
historical claims or immutable setting lore. Grain and pulse composition uses
dry stored edible mass; roots, fruit, fungi, browse, insects, fish, and meat use
fresh edible mass. Five plant systems and one browse-to-meat conversion pathway
are implemented.
"""

from __future__ import annotations

from .food import (
    FoodCategory,
    FrozenDict,
    ProductionScenario,
    ProductionSystem,
    ReferencePortfolio,
    SpeciesProfile,
    TechnologyPackage,
    TrapezoidResponse,
)


CALIBRATION_STATUS = "provisional"
CALIBRATION_BASIS = (
    "mechanism-test fixtures for rain-fed hand cultivation and improved "
    "preindustrial cultivation; empirical calibration is deferred"
)


FOODS = FrozenDict(
    {
        "food.grain": FoodCategory(
            "food.grain", "Dry grain", 3450.0, 0.110, 0.045, 0.080, False
        ),
        "food.pulse": FoodCategory(
            "food.pulse", "Dry pulses", 3400.0, 0.220, 0.080, 0.150, False
        ),
        "food.root": FoodCategory(
            "food.root", "Fresh roots and tubers", 800.0, 0.015, 0.003, 0.025, False
        ),
        "food.fruit": FoodCategory(
            "food.fruit", "Fresh fruit", 600.0, 0.007, 0.004, 0.020, False
        ),
        "food.fungus": FoodCategory(
            "food.fungus", "Fresh fungi", 280.0, 0.030, 0.004, 0.020, False
        ),
        "food.leafy_fibrous": FoodCategory(
            "food.leafy_fibrous",
            "Fresh leafy and fibrous vegetation",
            450.0,
            0.035,
            0.010,
            0.120,
            False,
        ),
        "food.insect_biomass": FoodCategory(
            "food.insect_biomass",
            "Fresh insect biomass",
            2200.0,
            0.550,
            0.250,
            0.060,
            True,
        ),
        "food.fish": FoodCategory(
            "food.fish", "Fresh fish", 1500.0, 0.200, 0.070, 0.0, True
        ),
        "food.dairy": FoodCategory(
            "food.dairy", "Stored dairy", 3880.0, 0.250, 0.320, 0.0, True
        ),
        "food.terrestrial_meat": FoodCategory(
            "food.terrestrial_meat",
            "Fresh terrestrial meat",
            2200.0,
            0.260,
            0.160,
            0.0,
            True,
        ),
    }
)


PRODUCTION_SYSTEMS = FrozenDict(
    {
        "grain": ProductionSystem(
            id="grain",
            name="Grain cultivation",
            output_food_id="food.grain",
            reference_yield_kg_per_ha_year=3200.0,
            edible_fraction=0.88,
            temperature_response=TrapezoidResponse(0, 12, 24, 38),
            required_growing_season_fraction=0.45,
            moisture_response=TrapezoidResponse(0.12, 0.42, 0.72, 1.01),
            nutrient_response_floor=0.25,
            slope_tolerance_m_per_km=180.0,
            waterlogging_sensitivity=0.85,
            salinity_sensitivity=0.90,
            processing_survival=0.94,
            storage_survival=0.82,
            labor_hours_per_ha_year=160.0,
            land_capability_weights={"cultivable_fields": 1.0},
        ),
        "pulses": ProductionSystem(
            id="pulses",
            name="Pulse cultivation",
            output_food_id="food.pulse",
            reference_yield_kg_per_ha_year=2200.0,
            edible_fraction=0.90,
            temperature_response=TrapezoidResponse(4, 15, 27, 40),
            required_growing_season_fraction=0.50,
            moisture_response=TrapezoidResponse(0.15, 0.40, 0.68, 0.96),
            nutrient_response_floor=0.35,
            slope_tolerance_m_per_km=165.0,
            waterlogging_sensitivity=0.80,
            salinity_sensitivity=0.92,
            processing_survival=0.95,
            storage_survival=0.84,
            labor_hours_per_ha_year=180.0,
            land_capability_weights={"cultivable_fields": 1.0},
        ),
        "roots": ProductionSystem(
            id="roots",
            name="Root cultivation",
            output_food_id="food.root",
            reference_yield_kg_per_ha_year=14000.0,
            edible_fraction=0.86,
            temperature_response=TrapezoidResponse(1, 10, 23, 36),
            required_growing_season_fraction=0.40,
            moisture_response=TrapezoidResponse(0.16, 0.48, 0.78, 1.01),
            nutrient_response_floor=0.30,
            slope_tolerance_m_per_km=150.0,
            waterlogging_sensitivity=1.00,
            salinity_sensitivity=0.82,
            processing_survival=0.94,
            storage_survival=0.62,
            labor_hours_per_ha_year=220.0,
            land_capability_weights={"cultivable_fields": 1.0, "wet_ground": 1.0},
        ),
        "fruit": ProductionSystem(
            id="fruit",
            name="Orchard and horticultural fruit",
            output_food_id="food.fruit",
            reference_yield_kg_per_ha_year=9000.0,
            edible_fraction=0.82,
            temperature_response=TrapezoidResponse(4, 14, 26, 39),
            required_growing_season_fraction=0.58,
            moisture_response=TrapezoidResponse(0.18, 0.50, 0.80, 1.01),
            nutrient_response_floor=0.30,
            slope_tolerance_m_per_km=115.0,
            waterlogging_sensitivity=0.92,
            salinity_sensitivity=0.88,
            processing_survival=0.92,
            storage_survival=0.50,
            labor_hours_per_ha_year=260.0,
            land_capability_weights={"orchard_ground": 1.0},
        ),
        "managed_leafy_browse_forage": ProductionSystem(
            id="managed_leafy_browse_forage",
            name="Managed fibrous browse and forage",
            output_food_id="food.leafy_fibrous",
            reference_yield_kg_per_ha_year=6500.0,
            edible_fraction=0.78,
            temperature_response=TrapezoidResponse(-5, 7, 25, 40),
            required_growing_season_fraction=0.35,
            moisture_response=TrapezoidResponse(0.08, 0.34, 0.82, 1.01),
            nutrient_response_floor=0.45,
            slope_tolerance_m_per_km=280.0,
            waterlogging_sensitivity=0.62,
            salinity_sensitivity=0.72,
            processing_survival=0.96,
            storage_survival=0.72,
            labor_hours_per_ha_year=100.0,
            land_capability_weights={"marginal_upland": 1.0},
        ),
        "browse_raised_meat": ProductionSystem(
            id="browse_raised_meat",
            name="Browse-fed pastoral meat",
            output_food_id="food.terrestrial_meat",
            # 455 kg output represents 6,500 kg forage at 7% mass conversion.
            reference_yield_kg_per_ha_year=455.0,
            edible_fraction=0.72,
            temperature_response=TrapezoidResponse(-5, 7, 25, 40),
            required_growing_season_fraction=0.35,
            moisture_response=TrapezoidResponse(0.08, 0.34, 0.82, 1.01),
            nutrient_response_floor=0.45,
            slope_tolerance_m_per_km=280.0,
            waterlogging_sensitivity=0.62,
            salinity_sensitivity=0.72,
            processing_survival=0.88,
            storage_survival=0.55,
            labor_hours_per_ha_year=150.0,
            land_capability_weights={"marginal_upland": 1.0},
            conversion_input_food_id="food.leafy_fibrous",
            conversion_output_mass_fraction=0.07,
        ),
    }
)


SPECIES = FrozenDict(
    {
        "species.harefolk": SpeciesProfile(
            "species.harefolk",
            "Harefolk",
            2250.0,
            55.0,
            35.0,
            30.0,
            0.0,
            {
                "food.grain": 0.88,
                "food.pulse": 0.80,
                "food.root": 0.86,
                "food.fruit": 0.90,
                "food.fungus": 0.72,
                "food.leafy_fibrous": 0.64,
                "food.insect_biomass": 0.38,
                "food.fish": 0.32,
                "food.dairy": 0.0,
                "food.terrestrial_meat": 0.30,
            },
        ),
        "species.pigfolk": SpeciesProfile(
            "species.pigfolk",
            "Pigfolk",
            2500.0,
            65.0,
            45.0,
            25.0,
            0.0,
            {
                "food.grain": 0.90,
                "food.pulse": 0.84,
                "food.root": 0.93,
                "food.fruit": 0.91,
                "food.fungus": 0.88,
                "food.leafy_fibrous": 0.40,
                "food.insect_biomass": 0.83,
                "food.fish": 0.89,
                "food.dairy": 0.0,
                "food.terrestrial_meat": 0.90,
            },
        ),
        "species.goatfolk": SpeciesProfile(
            "species.goatfolk",
            "Goatfolk",
            2400.0,
            60.0,
            32.0,
            45.0,
            0.0,
            {
                "food.grain": 0.76,
                "food.pulse": 0.74,
                "food.root": 0.70,
                "food.fruit": 0.74,
                "food.fungus": 0.56,
                "food.leafy_fibrous": 0.91,
                "food.insect_biomass": 0.27,
                "food.fish": 0.22,
                "food.dairy": 0.0,
                "food.terrestrial_meat": 0.20,
            },
        ),
        "species.catfolk": SpeciesProfile(
            "species.catfolk",
            "Catfolk",
            2400.0,
            90.0,
            55.0,
            0.0,
            65.0,
            {
                "food.grain": 0.22,
                "food.pulse": 0.18,
                "food.root": 0.20,
                "food.fruit": 0.23,
                "food.fungus": 0.20,
                "food.leafy_fibrous": 0.06,
                "food.insect_biomass": 0.91,
                "food.fish": 0.94,
                "food.dairy": 0.0,
                "food.terrestrial_meat": 0.96,
            },
        ),
        "species.otterfolk": SpeciesProfile(
            "species.otterfolk",
            "Otterfolk",
            2550.0,
            85.0,
            58.0,
            0.0,
            50.0,
            {
                "food.grain": 0.48,
                "food.pulse": 0.44,
                "food.root": 0.54,
                "food.fruit": 0.57,
                "food.fungus": 0.52,
                "food.leafy_fibrous": 0.12,
                "food.insect_biomass": 0.88,
                "food.fish": 0.98,
                "food.dairy": 0.0,
                "food.terrestrial_meat": 0.87,
            },
        ),
    }
)


SCENARIOS = FrozenDict(
    {
        "scenario.grain_monoculture": ProductionScenario(
            "scenario.grain_monoculture", "Grain monoculture", {},
            {"cultivable_fields": {"grain": 1.0}},
        ),
        "scenario.pulse_cultivation": ProductionScenario(
            "scenario.pulse_cultivation", "Pulse cultivation", {},
            {"cultivable_fields": {"pulses": 1.0}},
        ),
        "scenario.root_cultivation": ProductionScenario(
            "scenario.root_cultivation", "Root cultivation", {},
            {"cultivable_fields": {"roots": 1.0}, "wet_ground": {"roots": 1.0}},
        ),
        "scenario.fruit_orchards": ProductionScenario(
            "scenario.fruit_orchards", "Fruit orchards", {},
            {"orchard_ground": {"fruit": 1.0}},
        ),
        "scenario.mixed_fields": ProductionScenario(
            "scenario.mixed_fields",
            "Mixed grain, pulse, and root fields",
            {},
            {"cultivable_fields": {"grain": 0.45, "pulses": 0.25, "roots": 0.30}},
        ),
        "scenario.managed_browse": ProductionScenario(
            "scenario.managed_browse",
            "Managed browse",
            {},
            {"marginal_upland": {"managed_leafy_browse_forage": 1.0}},
        ),
        "scenario.pastoral_meat": ProductionScenario(
            "scenario.pastoral_meat",
            "Browse-fed pastoral meat",
            {},
            {"marginal_upland": {"browse_raised_meat": 1.0}},
        ),
        "scenario.mixed_fields_and_browse": ProductionScenario(
            "scenario.mixed_fields_and_browse",
            "Mixed fields and browse",
            {},
            {
                "cultivable_fields": {"grain": 0.45, "pulses": 0.25, "roots": 0.30},
                "wet_ground": {"roots": 1.0},
                "marginal_upland": {"managed_leafy_browse_forage": 1.0},
                "orchard_ground": {"fruit": 1.0},
            },
        ),
        "scenario.mixed_fields_browse_and_meat": ProductionScenario(
            "scenario.mixed_fields_browse_and_meat",
            "Mixed fields, browse, and pastoral meat",
            {},
            {
                "cultivable_fields": {"grain": 0.45, "pulses": 0.25, "roots": 0.30},
                "wet_ground": {"roots": 1.0},
                "marginal_upland": {
                    "managed_leafy_browse_forage": 0.60,
                    "browse_raised_meat": 0.40,
                },
                "orchard_ground": {"fruit": 1.0},
            },
        ),
    }
)


# Species-neutral proxies for population geography's candidate placement.
REFERENCE_HUMAN = SpeciesProfile(
    "reference_human", "Reference human", 2250.0, 55.0, 45.0, 25.0, 0.0,
    {food_id: 1.0 for food_id in FOODS},
)

REFERENCE_PORTFOLIOS = FrozenDict(
    {
        "portfolio.diversified-reference": ReferencePortfolio(
            "portfolio.diversified-reference",
            "Diversified human-baseline reference",
            {
                "grain": 0.38, "pulses": 0.20, "roots": 0.22, "fruit": 0.08,
                "managed_leafy_browse_forage": 0.12,
            },
            {
                "grain": "cultivable_fields", "pulses": "cultivable_fields", "roots": "wet_ground",
                "fruit": "orchard_ground", "managed_leafy_browse_forage": "marginal_upland",
            },
            stored_edible_fraction=0.72,
            annual_food_equivalent_kg_per_person=300.0,
        ),
    }
)


_BASELINE_SYSTEM_MULTIPLIERS = {system_id: 1.0 for system_id in PRODUCTION_SYSTEMS}

TECHNOLOGIES = FrozenDict(
    {
        "technology.baseline": TechnologyPackage(
            "technology.baseline",
            "Rain-fed hand cultivation and basic storage",
            _BASELINE_SYSTEM_MULTIPLIERS,
            1.0,
            1.0,
            _BASELINE_SYSTEM_MULTIPLIERS,
            aquatic_yield_multiplier_by_system={
                "lake_fishing": 0.62,
                "coastal_fishing": 0.58,
                "river_fishing": 0.65,
                "secondary_river_fishing": 0.60,
                "floodplain_fishing": 0.58,
                "estuary_fishing": 0.62,
            },
            aquatic_labor_multiplier_by_system={
                "lake_fishing": 1.0,
                "coastal_fishing": 1.1,
                "river_fishing": 1.0,
                "secondary_river_fishing": 1.08,
                "floodplain_fishing": 1.05,
                "estuary_fishing": 1.0,
            },
        ),
        "technology.improved_preindustrial": TechnologyPackage(
            "technology.improved_preindustrial",
            "Improved preindustrial cultivation, processing, and storage",
            {
                "grain": 1.18,
                "pulses": 1.12,
                "roots": 1.15,
                "fruit": 1.10,
                "managed_leafy_browse_forage": 1.06,
                "browse_raised_meat": 1.08,
            },
            1.04,
            1.15,
            {
                "grain": 0.82,
                "pulses": 0.85,
                "roots": 0.88,
                "fruit": 0.90,
                "managed_leafy_browse_forage": 0.86,
                "browse_raised_meat": 0.88,
            },
            aquatic_yield_multiplier_by_system={
                "lake_fishing": 0.82,
                "coastal_fishing": 0.78,
                "river_fishing": 0.84,
                "secondary_river_fishing": 0.80,
                "floodplain_fishing": 0.78,
                "estuary_fishing": 0.82,
            },
            aquatic_labor_multiplier_by_system={
                "lake_fishing": 0.78,
                "coastal_fishing": 0.82,
                "river_fishing": 0.76,
                "secondary_river_fishing": 0.80,
                "floodplain_fishing": 0.82,
                "estuary_fishing": 0.76,
            },
        ),
    }
)
